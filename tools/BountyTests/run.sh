#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
dir=$(mktemp -d)
trap 'rm -rf -- "$dir"' EXIT
cp ../../BountyFlow.cs ../../BountyDemo.cs "$dir/"
cp Program.cs.txt "$dir/Program.cs"
(
cd "$dir"
version=$(dotnet --version)
cat > BountyTests.csproj <<EOF
<Project Sdk="Microsoft.NET.Sdk">
  <PropertyGroup>
    <OutputType>Exe</OutputType>
    <TargetFramework>net${version%%.*}.0</TargetFramework>
    <ImplicitUsings>enable</ImplicitUsings>
    <Nullable>enable</Nullable>
    <NuGetAudit>false</NuGetAudit>
    <RestoreSources>\$(MSBuildProjectDirectory)</RestoreSources>
  </PropertyGroup>
</Project>
EOF
dotnet run --project BountyTests.csproj
)
