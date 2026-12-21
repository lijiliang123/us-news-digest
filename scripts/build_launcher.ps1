# 使用 Windows 内置 .NET 4.x C# 编译器构建轻量原生桌面控制台 .exe
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $PSScriptRoot
$SourceFile = Join-Path $PSScriptRoot "NewsDigestLauncher.cs"
$OutputExe = Join-Path $RootDir "美国新闻摘要控制台.exe"
$CscPath = "C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"

if (-not (Test-Path $CscPath)) {
    throw "未找到 Windows 内置 C# 编译器：$CscPath"
}

& $CscPath `
    /nologo `
    /utf8output `
    /target:winexe `
    /optimize+ `
    /out:$OutputExe `
    /reference:System.dll `
    /reference:System.Drawing.dll `
    /reference:System.Windows.Forms.dll `
    $SourceFile

if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}

$info = Get-Item $OutputExe
Write-Host ("编译成功：{0} ({1:N1} KB)" -f $info.FullName, ($info.Length / 1KB))
