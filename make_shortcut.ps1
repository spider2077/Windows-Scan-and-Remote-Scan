# Creates (or refreshes) the Start menu shortcut "Scan Remote". Run it again after moving this folder.
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
$python = (Get-Command pythonw.exe -ErrorAction Stop).Source
$link = Join-Path ([Environment]::GetFolderPath('Programs')) 'Scan Remote.lnk'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
$shortcut.TargetPath = $python
$shortcut.Arguments = '-X utf8 "' + (Join-Path $here 'scan_remote.py') + '" --window'
$shortcut.WorkingDirectory = $here
$shortcut.IconLocation = (Join-Path $here 'scan.ico') + ',0'
$shortcut.Description = 'Scan on this PC or from the phone'
$shortcut.Save()
"Created: $link"
"Target:  $python $($shortcut.Arguments)"
