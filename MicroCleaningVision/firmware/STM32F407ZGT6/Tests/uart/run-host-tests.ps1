param(
    [string]$Compiler = 'gcc',
    [string]$BuildDirectory = (Join-Path ([System.IO.Path]::GetTempPath()) 'mcv-f407-uart-tests')
)

$ErrorActionPreference = 'Stop'
$uart = Join-Path $PSScriptRoot '../../USER/uart'
New-Item -ItemType Directory -Force -Path $BuildDirectory | Out-Null

foreach ($bench in @('1', '0')) {
    $binary = Join-Path $BuildDirectory "test_uart_$bench.exe"
    $argsForCompiler = @(
        '-std=c99', '-Wall', '-Wextra', '-Werror', "-DMCV_UART_BENCH_ENABLE=$bench",
        '-I', $PSScriptRoot, '-I', $uart,
        (Join-Path $PSScriptRoot 'test_uart.c'),
        (Join-Path $uart 'uart_rx.c'), (Join-Path $uart 'uart_tx.c'),
        (Join-Path $uart 'uart_app.c'), (Join-Path $uart 'uart_port.c'), '-o', $binary
    )
    & $Compiler @argsForCompiler
    if ($LASTEXITCODE -ne 0) { throw "Build failed for MCV_UART_BENCH_ENABLE=$bench" }
    Write-Output "MCV_UART_BENCH_ENABLE=$bench"
    & $binary
    if ($LASTEXITCODE -ne 0) { throw "Tests failed for MCV_UART_BENCH_ENABLE=$bench" }
}
