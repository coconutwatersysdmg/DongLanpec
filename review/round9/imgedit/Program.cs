using System.Drawing;
using System.Drawing.Text;

var mode = args.Length > 0 ? args[0] : "measure";
var img = args[1];

using var bmp = new Bitmap(img);
using var g = Graphics.FromImage(bmp);
g.TextRenderingHint = TextRenderingHint.AntiAliasGridFit;
Console.WriteLine($"image {bmp.Width}x{bmp.Height}");

if (mode == "cols")
{
    int y0 = int.Parse(args[2]), y1 = int.Parse(args[3]);
    bool prev = false; int start = 0;
    for (int x = 0; x < bmp.Width; x++)
    {
        bool hit = false;
        for (int y = y0; y < y1; y++)
        {
            var c = bmp.GetPixel(x, y);
            if (c.R < 110 && c.G < 110 && c.B < 110) { hit = true; break; }
        }
        if (hit && !prev) start = x;
        if (!hit && prev && x - start > 1) Console.WriteLine($"{start}-{x-1} w={x-start}");
        prev = hit;
    }
    if (prev) Console.WriteLine($"{start}-{bmp.Width-1}");
    return;
}

if (mode == "bbox")
{
    int x0 = int.Parse(args[2]), y0 = int.Parse(args[3]), x1 = int.Parse(args[4]), y1 = int.Parse(args[5]);
    int minX = bmp.Width, maxX = 0, minY = bmp.Height, maxY = 0;
    for (int y = y0; y < y1; y++)
    {
        for (int x = x0; x < x1; x++)
        {
            var c = bmp.GetPixel(x, y);
            if (c.R < 110 && c.G < 110 && c.B < 110)
            {
                minX = Math.Min(minX, x); maxX = Math.Max(maxX, x);
                minY = Math.Min(minY, y); maxY = Math.Max(maxY, y);
            }
        }
    }
    Console.WriteLine($"bbox {minX},{minY},{maxX},{maxY} w={maxX-minX+1} h={maxY-minY+1}");
    return;
}

if (mode == "measure")
{
    int minX = bmp.Width, maxX = 0, minY = bmp.Height, maxY = 0;
    for (int y = 420; y < 495; y++)
    {
        for (int x = 420; x < 780; x++)
        {
            var c = bmp.GetPixel(x, y);
            if (c.R < 110 && c.G < 110 && c.B < 110)
            {
                minX = Math.Min(minX, x); maxX = Math.Max(maxX, x);
                minY = Math.Min(minY, y); maxY = Math.Max(maxY, y);
            }
        }
    }
    Console.WriteLine($"bbox {minX},{minY},{maxX},{maxY} w={maxX-minX+1} h={maxY-minY+1}");

    foreach (int size in new[] { 18, 19, 20, 21, 22, 23, 24, 25, 26 })
    {
        using var f = new Font("Microsoft YaHei", size, FontStyle.Regular, GraphicsUnit.Pixel);
        var s1 = g.MeasureString("管口定义Agent", f, int.MaxValue, StringFormat.GenericTypographic);
        var s2 = g.MeasureString("管口及附件定义Agent", f, int.MaxValue, StringFormat.GenericTypographic);
        Console.WriteLine($"size={size} old={s1.Width:F1}x{s1.Height:F1} new={s2.Width:F1}x{s2.Height:F1}");
    }
    return;
}

if (mode == "crop")
{
    var dst = args[2];
    int x0 = int.Parse(args[3]), y0 = int.Parse(args[4]), w = int.Parse(args[5]), h = int.Parse(args[6]);
    using var crop = new Bitmap(w, h);
    using var cg = Graphics.FromImage(crop);
    cg.DrawImage(bmp, new Rectangle(0, 0, w, h), new Rectangle(x0, y0, w, h), GraphicsUnit.Pixel);
    using var pen = new Pen(Color.Red, 1);
    for (int x = 0; x < w; x += 50) cg.DrawLine(pen, x, 0, x, h);
    for (int y = 0; y < h; y += 50) cg.DrawLine(pen, 0, y, w, y);
    crop.Save(dst, System.Drawing.Imaging.ImageFormat.Png);
    Console.WriteLine($"saved {dst}");
    return;
}

if (mode == "edit")
{
    var dst = args[2];
    // Cover only the existing label, preserving surrounding lines/icons.
    using var brush = new SolidBrush(Color.White);
    g.FillRectangle(brush, 680, 620, 255, 55);
    using var font = new Font("Microsoft YaHei", 32, FontStyle.Regular, GraphicsUnit.Pixel);
    using var textBrush = new SolidBrush(Color.FromArgb(45, 45, 45));
    var text = "管口及附件定义Agent";
    var size = g.MeasureString(text, font, int.MaxValue, StringFormat.GenericTypographic);
    float centerX = 806.5f;
    float x = centerX - size.Width / 2f;
    float y = 618f;
    g.DrawString(text, font, textBrush, x, y, StringFormat.GenericTypographic);
    bmp.Save(dst, System.Drawing.Imaging.ImageFormat.Png);
    Console.WriteLine($"saved {dst} textbox={x:F1},{y:F1},{size.Width:F1}x{size.Height:F1}");
}
