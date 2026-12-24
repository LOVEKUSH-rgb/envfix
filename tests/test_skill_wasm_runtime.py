"""Security tests for the import-free, resource-bounded WebAssembly runtime."""
import sys
from pathlib import Path
import pytest
import wasmtime

BACKEND_DIR = Path(__file__).resolve().parents[1] / "envfix-backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))
from skill_wasm_runtime import SkillWasmError, execute_wasm_module

def compile_wat(source):
    return wasmtime.wat2wasm(source)

def test_executes_json_abi_module():
    module = compile_wat(r'''
      (module
        (memory (export "memory") 1 1)
        (data (i32.const 0) "{\22ok\22:true}")
        (func (export "alloc") (param i32) (result i32) (i32.const 1024))
        (func (export "run") (param i32 i32) (result i64) (i64.const 11))
      )
    ''')
    assert execute_wasm_module(module, {"question": "hello"}) == {"ok": True}

def test_rejects_any_host_import():
    module = compile_wat('''
      (module (import "env" "dangerous" (func))
        (memory (export "memory") 1)
        (func (export "alloc") (param i32) (result i32) (i32.const 1024))
        (func (export "run") (param i32 i32) (result i64) (i64.const 0)))
    ''')
    with pytest.raises(SkillWasmError, match="host imports"):
        execute_wasm_module(module, {})

def test_fuel_stops_infinite_loop():
    module = compile_wat('''
      (module (memory (export "memory") 1)
        (func (export "alloc") (param i32) (result i32) (i32.const 1024))
        (func (export "run") (param i32 i32) (result i64)
          (loop $forever (br $forever)) (i64.const 0)))
    ''')
    with pytest.raises(SkillWasmError, match="resource budget"):
        execute_wasm_module(module, {})

def test_rejects_invalid_and_oversized_input():
    with pytest.raises(SkillWasmError, match="valid WebAssembly"):
        execute_wasm_module(b"nope", {})
    with pytest.raises(SkillWasmError, match="16 KB"):
        execute_wasm_module(bytes([0,97,115,109,1,0,0,0]), {"text": "x"*17000})
