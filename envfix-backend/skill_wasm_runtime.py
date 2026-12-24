"""Import-free, fuel- and memory-bounded WebAssembly skill runtime."""
from __future__ import annotations
import json
import threading
from typing import Any

MAX_WASM_MODULE_BYTES = 512 * 1024
MAX_WASM_INPUT_BYTES = 16 * 1024
MAX_WASM_OUTPUT_BYTES = 16 * 1024
MAX_WASM_MEMORY_BYTES = 16 * 1024 * 1024
WASM_FUEL_LIMIT = 2_000_000
WASM_STORAGE_PREFIX = "wasm-base64:"
_EXECUTION_SLOTS = threading.BoundedSemaphore(2)

class SkillWasmError(ValueError):
    """A module violated EnvFix's constrained WebAssembly contract."""

def execute_wasm_module(module_bytes: bytes, input_value: dict[str, Any]) -> dict[str, Any]:
    """Run exports memory, alloc(i32)->i32 and run(i32,i32)->i64.

    run returns (output_pointer << 32) | output_length. No host imports are linked.
    """
    if not isinstance(module_bytes, (bytes, bytearray, memoryview)) or not module_bytes or len(module_bytes) > MAX_WASM_MODULE_BYTES:
        raise SkillWasmError("WebAssembly module is missing or exceeds the 512 KB limit")
    module_bytes = bytes(module_bytes)
    if not module_bytes.startswith(b"\x00asm\x01\x00\x00\x00"):
        raise SkillWasmError("The selected module is not a valid WebAssembly binary")
    try:
        encoded = json.dumps(input_value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise SkillWasmError("Execution input must be JSON-compatible") from exc
    if len(encoded) > MAX_WASM_INPUT_BYTES:
        raise SkillWasmError("Execution input exceeds the 16 KB limit")
    if not _EXECUTION_SLOTS.acquire(timeout=2):
        raise SkillWasmError("WebAssembly runtime is busy; retry shortly")
    try:
        try:
            import wasmtime
        except ImportError as exc:
            raise SkillWasmError("The WebAssembly runtime dependency is not installed") from exc
        config = wasmtime.Config()
        config.consume_fuel = True
        engine = wasmtime.Engine(config)
        module = wasmtime.Module(engine, module_bytes)
        if module.imports:
            raise SkillWasmError("WebAssembly modules with host imports are not permitted")
        store = wasmtime.Store(engine)
        store.set_fuel(WASM_FUEL_LIMIT)
        store.set_limits(memory_size=MAX_WASM_MEMORY_BYTES, table_elements=1000, instances=1, tables=1, memories=1)
        instance = wasmtime.Linker(engine).instantiate(store, module)
        exports = instance.exports(store)
        memory, allocate, run = exports["memory"], exports["alloc"], exports["run"]
        input_ptr = int(allocate(store, len(encoded)))
        if input_ptr < 0 or input_ptr + len(encoded) > memory.data_len(store):
            raise SkillWasmError("Module returned an invalid input memory range")
        memory.write(store, encoded, input_ptr)
        packed = int(run(store, input_ptr, len(encoded))) & ((1 << 64) - 1)
        output_ptr, output_len = packed >> 32, packed & 0xffffffff
        if output_len > MAX_WASM_OUTPUT_BYTES:
            raise SkillWasmError("WebAssembly output exceeds the 16 KB limit")
        if output_ptr + output_len > memory.data_len(store):
            raise SkillWasmError("Module returned an invalid output memory range")
        output = json.loads(bytes(memory.read(store, output_ptr, output_ptr + output_len)).decode("utf-8"))
        if not isinstance(output, dict):
            raise SkillWasmError("WebAssembly output must be a JSON object")
        return output
    except SkillWasmError:
        raise
    except Exception as exc:
        raise SkillWasmError("WebAssembly execution failed or exceeded its resource budget") from exc
    finally:
        _EXECUTION_SLOTS.release()
