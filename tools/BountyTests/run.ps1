$ErrorActionPreference = 'Stop'
$dir = Join-Path ([IO.Path]::GetTempPath()) ('BountyTests-' + [guid]::NewGuid())
New-Item -ItemType Directory -Path $dir | Out-Null
try {
    Copy-Item "$PSScriptRoot/../../BountyFlow.cs", "$PSScriptRoot/../../BountyDemo.cs" -Destination $dir
    Copy-Item "$PSScriptRoot/Program.cs.txt" "$dir/Program.cs"
    Push-Location $dir
    try {
        $major = (dotnet --version).Split('.')[0]
        if ([int]$major -lt 8) { throw 'Requires .NET SDK 8+' }
        @"
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>net$major.0</TargetFramework>
    <ImplicitUsings>enable</ImplicitUsings>
    <Nullable>enable</Nullable>
    <NuGetAudit>false</NuGetAudit>
    <RestoreSources>$dir</RestoreSources>
  </PropertyGroup>
</Project>
"@ | Set-Content -Encoding UTF8 BountyTests.csproj
        dotnet run --project BountyTests.csproj
        if ($LASTEXITCODE -ne 0) { throw "Tests failed: $LASTEXITCODE" }
    } finally { Pop-Location }
} finally { Remove-Item -LiteralPath $dir -Recurse -Force }
