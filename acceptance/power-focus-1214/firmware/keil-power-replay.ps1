$ErrorActionPreference='Stop'
$fw=(Get-Location).Path
if (!(Test-Path -LiteralPath 'MDK-ARM\MicroCleaningVision_F407_Stage332A.uvprojx')) {throw 'Run from STM32F407ZGT6/'}

$out=Join-Path $env:TEMP ('mcv-compiler-output-'+[Guid]::NewGuid().ToString('N').Substring(0,10))
Write-Output "Logs and firmware: $out"
if(!(Test-Path $out)){New-Item -ItemType Directory -Path $out | Out-Null}
$wd=Join-Path $env:TEMP ('mcvz-fw-'+[Guid]::NewGuid().ToString('N').Substring(0,10))
New-Item -ItemType Directory -Path $wd | Out-Null
foreach($dir in @('Core','Drivers','USER','MDK-ARM')){Copy-Item -LiteralPath (Join-Path $fw $dir) -Destination $wd -Recurse}
$inputFiles=@()
foreach ($dir in @('Core','Drivers','USER','MDK-ARM')){
  foreach($src in Get-ChildItem -LiteralPath $dir -Recurse -File){
    $rel=[IO.Path]::GetRelativePath($fw,$src.FullName)
    $hash=(Get-FileHash -Algorithm SHA256 -LiteralPath $src.FullName).Hash
    if($hash -ne (Get-FileHash -Algorithm SHA256 -LiteralPath (Join-Path $wd $rel)).Hash){ throw $rel }
    $inputFiles+=($hash.ToLower()+'  '+$rel.Replace('\','/'))
  }
}
$inputFiles | Set-Content -LiteralPath (Join-Path $out 'input-sha256.txt') -Encoding ascii
$project=Join-Path $wd 'MDK-ARM\MicroCleaningVision_F407_Stage332A.uvprojx'
[xml]$xml=Get-Content -LiteralPath $project -Raw
if($xml.SelectNodes('//RunUserProg1[text()!="0"]|//RunUserProg2[text()!="0"]|//UserProg1Name[text()]|//UserProg2Name[text()]').Count -ne 0){throw 'Unexpected build hook'}
$log=Join-Path $wd 'build.log'
"Mirror $wd | original $fw | files $($inputFiles.Count)" | Tee-Object -FilePath (Join-Path $out 'build-record.txt')
$uv=Start-Process -FilePath 'D:\tool\Keil_v5\UV4\UV4.exe' -WorkingDirectory $wd -WindowStyle Hidden -ArgumentList @('-r',$project,'-o',$log) -PassThru -Wait 
"UV4 exit $($uv.ExitCode)" | Tee-Object -FilePath (Join-Path $out 'build-record.txt') -Append
Copy-Item -LiteralPath $log -Destination $out
Get-Content $log -Tail 14
if ($uv.ExitCode -gt 1 -or !(Select-String -LiteralPath $log -Pattern '0 Error\(s\)')){throw 'Compiler reported a failure'}
foreach($ext in @('hex','axf')){
 $p=Join-Path $wd ('MDK-ARM\MicroCleaningVision_F407_Stage332A\MicroCleaningVision_F407_Stage332A.'+$ext)
 Copy-Item -LiteralPath $p -Destination $out
 Get-FileHash -LiteralPath $p -Algorithm SHA256 | Format-List Path,Hash
}
