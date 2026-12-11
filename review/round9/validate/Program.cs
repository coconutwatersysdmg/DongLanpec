using DocumentFormat.OpenXml;
using DocumentFormat.OpenXml.Packaging;
using DocumentFormat.OpenXml.Validation;

var files = args;
foreach (var file in files)
{
    Console.WriteLine($"### {file}");
    try
    {
        using var doc = PresentationDocument.Open(file, false);
        var validator = new OpenXmlValidator(FileFormatVersions.Office2019);
        int i = 0;
        foreach (var err in validator.Validate(doc))
        {
            i++;
            if (i > 200) { Console.WriteLine("... truncated"); break; }
            Console.WriteLine($"{i}. {err.Description}\n   Part: {err.Part?.Uri}\n   Path: {err.Path?.XPath}");
        }
        Console.WriteLine($"errors={i}");
    }
    catch (Exception ex)
    {
        Console.WriteLine($"EXCEPTION {ex.GetType().Name}: {ex.Message}");
    }
}
