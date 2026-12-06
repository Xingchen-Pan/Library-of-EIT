param(
    [string[]]$Path,
    [string]$Folder,
    [string]$Language = "zh-Hans-CN"
)

if ($Folder) {
    $Path = @(Get-ChildItem -LiteralPath $Folder -File |
        Where-Object { $_.Extension -match '^\.(jpg|jpeg|png|bmp|tif|tiff|webp)$' } |
        Sort-Object Name | ForEach-Object { $_.FullName })
}
if (-not $Path -or $Path.Count -eq 0) {
    Write-Output '{"error":"no input files"}'
    exit 2
}

$ErrorActionPreference = "Stop"

# WinRT async helpers --------------------------------------------------------
Add-Type -AssemblyName System.Runtime.WindowsRuntime | Out-Null
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq "AsTask" -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq "IAsyncOperation``1"
    })[0]

function Await($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    $netTask.Result
}

# Pick an OCR engine: requested language, else user profile, else first available
$lang = New-Object Windows.Globalization.Language -ArgumentList $Language
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)
if ($null -eq $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
if ($null -eq $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage((New-Object Windows.Globalization.Language -ArgumentList "en-US"))
}
if ($null -eq $engine) { Write-Output '{"error":"no OCR engine available"}'; exit 2 }

$results = @()
foreach ($p in $Path) {
    $item = [ordered]@{ file = [System.IO.Path]::GetFileName($p); ok = $false }
    try {
        $file = Await ([Windows.Storage.StorageFile]::GetFileFromPathAsync((Resolve-Path $p).Path)) ([Windows.Storage.StorageFile])
        $stream = Await ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $decoder = Await ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        $ocr = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
        $lines = @()
        foreach ($line in $ocr.Lines) {
            $words = @($line.Words)
            if ($words.Count -eq 0) { continue }
            $x0 = [double]::MaxValue; $y0 = [double]::MaxValue
            $x1 = [double]::MinValue; $y1 = [double]::MinValue
            foreach ($wd in $words) {
                $r = $wd.BoundingRect
                if ($r.X -lt $x0) { $x0 = $r.X }
                if ($r.Y -lt $y0) { $y0 = $r.Y }
                if (($r.X + $r.Width) -gt $x1) { $x1 = $r.X + $r.Width }
                if (($r.Y + $r.Height) -gt $y1) { $y1 = $r.Y + $r.Height }
            }
            $lines += [ordered]@{
                text = $line.Text
                x = [math]::Round($x0); y = [math]::Round($y0)
                w = [math]::Round($x1 - $x0); h = [math]::Round($y1 - $y0)
            }
        }
        $item.ok = $true
        $item.width = $decoder.PixelWidth
        $item.height = $decoder.PixelHeight
        $item.lines = $lines
        $stream.Dispose()
    }
    catch {
        $item.error = $_.Exception.Message
    }
    $results += $item
}

$results | ConvertTo-Json -Depth 6 -Compress
