# Build the Indeo 3 -> Video 1 converter CLI (work\video\ivconv.exe).
# Uses only the .NET Framework 4 C# compiler that ships with Windows.
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$csc  = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework\v4.0.30319\csc.exe' }
$out = Join-Path $root 'work\video'
New-Item -ItemType Directory -Force $out | Out-Null
$lib = 'Indeo3.cs','Video1Enc.cs','Video1Dec.cs','AviIO.cs','MovieConvert.cs','MovieEdits.cs' | ForEach-Object { Join-Path $root "installer\$_" }

& $csc /nologo /optimize /out:"$out\ivconv.exe" (Join-Path $PSScriptRoot 'mkvideo1.cs') @lib
if ($LASTEXITCODE) { throw 'ivconv build failed' }
