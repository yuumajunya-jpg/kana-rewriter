# Experimental Windows x64 build. Supply ONNX Runtime 1.20.1 onnxruntime_c_api.h
# in build/ and run from the repository root with an LLVM bin directory.
param([Parameter(Mandatory)][string]$LlvmBin)
$ErrorActionPreference = 'Stop'
if (!(Test-Path build/onnxruntime_c_api.h)) { throw 'Missing build/onnxruntime_c_api.h' }
# Freestanding x64 uses the same calling convention without Windows SDK headers.
New-Item -Type Directory -Force build/qheaders | Out-Null
Set-Content build/qheaders/stdlib.h '#include <stddef.h>' -Encoding ascii
Set-Content build/qheaders/string.h '#pragma once' -Encoding ascii
& "$LlvmBin/clang.exe" --target=x86_64-pc-windows-msvc -std=c++20 -ffreestanding -U_WIN32 -O3 -mavx2 -ffp-contract=off -fno-exceptions -fno-rtti -Ibuild/qheaders -Ibuild -c native/qwen_delta.cpp -o build/qwen_group.obj
if ($LASTEXITCODE) { throw 'Compile failed' }
& "$LlvmBin/ld.lld.exe" -flavor link /dll /noentry /nodefaultlib /out:build/qwen_group.dll build/qwen_group.obj
if ($LASTEXITCODE) { throw 'Link failed' }
