# Talks to the scanner through Windows Image Acquisition (the same service the Windows Scan app uses).
# Prints one JSON line: {"ok":true,...} or {"ok":false,"hresult":"8021xxxx","error":"..."}.
# -Left/-Top/-Width/-Height: the area to scan, in 1/10000 of the glass (0 0 10000 10000 = all of it).
param([int]$Dpi = 200, [int]$Intent = 1, [string]$Out = "", [switch]$Check,
      [int]$Left = 0, [int]$Top = 0, [int]$Width = 10000, [int]$Height = 10000)
$ErrorActionPreference = 'Stop'
function Emit($o) { $o | ConvertTo-Json -Compress }
function SetP($props, $id, $v) { foreach ($p in $props) { if ($p.PropertyID -eq $id) { $p.Value = $v; return } } }
function GetP($props, $id) { foreach ($p in $props) { if ($p.PropertyID -eq $id) { return $p.Value } } }
try {
    $manager = New-Object -ComObject WIA.DeviceManager
    $info = $null
    foreach ($d in $manager.DeviceInfos) { if ($d.Type -eq 1) { $info = $d; break } }   # 1 = scanner
    if (-not $info) { Emit @{ ok = $false; hresult = '80210015'; error = 'No scanner found' }; exit 0 }
    $name = GetP $info.Properties 7
    if (-not $name) { foreach ($p in $info.Properties) { if ($p.Name -eq 'Name') { $name = $p.Value } } }
    $dev = $info.Connect()
    if ($Check) { Emit @{ ok = $true; name = $name; bedW = (GetP $dev.Properties 3074); bedH = (GetP $dev.Properties 3075) }; exit 0 }
    $item = $dev.Items.Item(1)
    $x = 0; $y = 0; $fullW = 0; $fullH = 0
    SetP $item.Properties 6146 $Intent      # 1 colour, 2 greyscale, 4 black and white
    SetP $item.Properties 6147 $Dpi
    SetP $item.Properties 6148 $Dpi
    try {                                   # whole glass, at the chosen resolution
        $w = GetP $dev.Properties 3074; $h = GetP $dev.Properties 3075   # bed size, 1/1000 inch
        if ($w -and $h) {
            $fullW = [int][math]::Floor($w * $Dpi / 1000); $fullH = [int][math]::Floor($h * $Dpi / 1000)
            $x = [int][math]::Floor($fullW * $Left / 10000); $y = [int][math]::Floor($fullH * $Top / 10000)
            $cw = [math]::Max(16, [int][math]::Floor($fullW * $Width / 10000)); $ch = [math]::Max(16, [int][math]::Floor($fullH * $Height / 10000))
            if ($x + $cw -gt $fullW) { $x = $fullW - $cw }
            if ($y + $ch -gt $fullH) { $y = $fullH - $ch }
            SetP $item.Properties 6149 0; SetP $item.Properties 6150 0
            SetP $item.Properties 6151 $cw; SetP $item.Properties 6152 $ch      # size first, then position
            SetP $item.Properties 6149 $x; SetP $item.Properties 6150 $y
        }
    } catch { }
    $image = $item.Transfer('{B96B3CAE-0728-11D3-9D7B-0000F81EF32E}')   # BMP
    if (Test-Path -LiteralPath $Out) { Remove-Item -LiteralPath $Out -Force }
    $image.SaveFile($Out)
    Emit @{ ok = $true; name = $name; width = $image.Width; height = $image.Height; x = $x; y = $y; fullW = $fullW; fullH = $fullH }
} catch {
    $e = $_.Exception
    while ($e.InnerException) { $e = $e.InnerException }
    Emit @{ ok = $false; hresult = ('{0:X8}' -f $e.HResult); error = $e.Message.Trim() }
}
