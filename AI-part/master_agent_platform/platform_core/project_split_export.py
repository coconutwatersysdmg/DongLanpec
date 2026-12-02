"""Export project handoff documents from versioned data-space inputs."""

from collections import defaultdict
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from vendor.project_agent.product_export import export_split

from .fabric import digest


def export_project_split(destination, project, products, sources):
    destination = Path(destination)
    by_file = defaultdict(list)
    for product in products:
        by_file[product.get("_file")].append(product)
    written, skipped = 0, []
    with TemporaryDirectory(prefix="project-split-", dir=destination.parent) as tmp:
        staging = Path(tmp)
        package = staging / "documents.zip"
        with ZipFile(package, "w", ZIP_DEFLATED) as archive:
            for index, (filename, group) in enumerate(by_file.items(), 1):
                matches = [source for source in sources if Path(source["path"]).name == filename]
                valid = (len(matches) == 1 and Path(matches[0]["path"]).suffix.lower() == ".pdf"
                         and Path(matches[0]["path"]).is_file() and digest(matches[0]["path"]) == matches[0].get("sha256"))
                if not valid:
                    skipped.extend(dict(tag=p.get("设备位号", ""), reason="没有匹配到可验证的原始 PDF") for p in group)
                    continue
                source = matches[0]
                folder = staging / f"输入文件-{index:02d}"
                result = export_split(str(folder), project, group, source["path"],
                                      source_name=source.get("title"), clean=False)
                skipped.extend(result["skipped"])
                if not result["items"]:
                    continue
                index_file = folder / "project_meta.json"
                if not index_file.is_file():
                    skipped.extend(dict(tag=item["tag"], reason="项目索引写入失败") for item in result["items"])
                    continue
                archive.write(index_file, index_file.relative_to(staging).as_posix())
                for item in result["items"]:
                    for key in ("pdf", "meta"):
                        member = Path(item[key])
                        archive.write(member, member.relative_to(staging).as_posix())
                written += result["ok"]
            archive.writestr("handoff.json", json.dumps(dict(products=written, skipped=skipped), ensure_ascii=False, indent=2))
        if not written:
            reasons = "；".join(f"{p['tag']} · {p['reason']}" for p in skipped)
            raise ValueError("没有可导出的产品资料。" + reasons)
        with ZipFile(package) as archive:
            if archive.testzip():
                raise ValueError("产品资料分包写入校验失败。")
        os.replace(package, destination)
    return dict(products=written, skipped=skipped)
