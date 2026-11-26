# Synthetic OCR fixture; no real account or personal information.
param([string]$OutputPath)
Add-Type -AssemblyName System.Drawing
$bitmap = New-Object Drawing.Bitmap 1100,600
$graphics = [Drawing.Graphics]::FromImage($bitmap)
$graphics.Clear([Drawing.Color]::White)
$font = New-Object Drawing.Font 'Microsoft YaHei',30
$lines = @('模拟转账回执','收款人：张三','收款账号：6222 0000 0000 1028','转账金额：500元','付款账号：6222 9999 9999 0826','余额：999500.00元')
for ($i=0; $i -lt $lines.Count; $i++) { $graphics.DrawString($lines[$i],$font,[Drawing.Brushes]::Black,30,(25+85*$i)) }
$stream = New-Object IO.MemoryStream
$bitmap.Save($stream,[Drawing.Imaging.ImageFormat]::Png)
if ($OutputPath) { [IO.File]::WriteAllBytes($OutputPath,$stream.ToArray()) }
else { [Console]::Write([Convert]::ToBase64String($stream.ToArray())) }
$stream.Dispose(); $font.Dispose(); $graphics.Dispose(); $bitmap.Dispose()
