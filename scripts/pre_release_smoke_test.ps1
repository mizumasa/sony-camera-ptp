[CmdletBinding()]
param(
    [string]$PythonVersion = "3.11",
    [switch]$KeepEnvironment
)

$ErrorActionPreference = "Stop"

if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
    throw "uv was not found. Install uv before running this smoke test."
}

$packageRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$testEnvironment = Join-Path $env:TEMP ("sony-camera-ptp-smoke-" + [guid]::NewGuid().ToString("N"))

$libusbRoot = $env:LIBUSB_ROOT
if (-not $libusbRoot -and $env:CONDA_PREFIX) {
    $condaLibrary = Join-Path $env:CONDA_PREFIX "Library"
    if (Test-Path -LiteralPath $condaLibrary -PathType Container) {
        $libusbRoot = $condaLibrary
    }
}

if (-not $libusbRoot) {
    throw "LIBUSB_ROOT is not set. Set it to a libusb development prefix, for example <conda>\Library."
}

$libusbRoot = (Resolve-Path -LiteralPath $libusbRoot).Path
$libusbBin = Join-Path $libusbRoot "bin"
if (Test-Path -LiteralPath $libusbBin -PathType Container) {
    $env:PATH = "$libusbBin;$env:PATH"
    $env:LIBUSB_BIN = $libusbBin
}
$env:LIBUSB_ROOT = $libusbRoot

try {
    Write-Host "Package root: $packageRoot"
    Write-Host "Python: $PythonVersion"
    Write-Host "libusb: $libusbRoot"

    & uv venv $testEnvironment --python $PythonVersion
    if ($LASTEXITCODE -ne 0) {
        throw "uv venv failed."
    }

    $testPython = Join-Path $testEnvironment "Scripts\python.exe"
    Push-Location $packageRoot
    try {
        & uv pip install . --python $testPython
        if ($LASTEXITCODE -ne 0) {
            throw "uv pip install failed."
        }
    }
    finally {
        Pop-Location
    }

    $smokeCode = @'
from sony_camera_ptp import CameraManager
import os

_libusb_dll_directory = None
if hasattr(os, "add_dll_directory") and os.environ.get("LIBUSB_BIN"):
    _libusb_dll_directory = os.add_dll_directory(os.environ["LIBUSB_BIN"])

manager = CameraManager()
devices = manager.enumerate()
if not devices:
    raise SystemExit("No camera detected")

info = devices[0]
camera = manager.connect(info)
session_open = False
try:
    print(f"Camera: {info.manufacturer} {info.product} [{info.serial_number}]")
    camera.open_session()
    session_open = True
    print("PTP session: OK")
finally:
    if session_open:
        try:
            camera.close_session()
        except Exception:
            pass
    camera.close()

print("Connection smoke test: PASS")
'@

    $smokeScript = Join-Path $testEnvironment "smoke_test.py"
    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    [System.IO.File]::WriteAllText($smokeScript, $smokeCode, $utf8NoBom)
    & $testPython $smokeScript
    if ($LASTEXITCODE -ne 0) {
        throw "Camera connection smoke test failed."
    }

    Write-Host "Pre-release smoke test passed."
    if ($KeepEnvironment) {
        Write-Host "Environment kept at: $testEnvironment"
    }
}
finally {
    if (-not $KeepEnvironment -and (Test-Path -LiteralPath $testEnvironment)) {
        Remove-Item -LiteralPath $testEnvironment -Recurse -Force
    }
}
