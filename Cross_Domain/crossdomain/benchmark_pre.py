import csv
import importlib
import json
import math
from datetime import datetime
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

VENV_PYTHON = Path(__file__).resolve().parent / ".venv" / "bin" / "python"
if (
    VENV_PYTHON.exists()
    and os.environ.get("CROSSDOMAIN_SKIP_VENV_REEXEC") != "1"
    and Path(sys.executable) != VENV_PYTHON
):
    os.execv(str(VENV_PYTHON), [str(VENV_PYTHON), *sys.argv])

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.asymmetric import ec

try:
    from charm.toolbox.pairinggroup import G1, ZR, PairingGroup, pair as charm_pair
except ImportError:
    G1 = None
    ZR = None
    PairingGroup = None
    charm_pair = None

try:
    from py_ecc.optimized_bn128 import (
        G1 as BN128_G1,
        add as bn128_add,
        multiply as bn128_multiply,
    )
    from py_ecc.optimized_bls12_381 import (
        G1 as BLS_G1,
        G2 as BLS_G2,
        final_exponentiate as bls_final_exponentiate,
        multiply as bls_multiply,
        pairing as bls_pairing,
    )
except ImportError:
    BN128_G1 = None
    bn128_add = None
    bn128_multiply = None
    BLS_G1 = None
    BLS_G2 = None
    bls_final_exponentiate = None
    bls_multiply = None
    bls_pairing = None


ROOT_DIR = Path(__file__).resolve().parent
L_VALUES = range(5, 55, 5)
OUTPUT_DIR = ROOT_DIR / "benchmark_results"

RLWE_POLY_DEGREE = 16
RLWE_MODULUS = 12289
PRE_ITERATIONS = int(os.environ.get("PRE_ITERATIONS", "1000"))
BLOCKCHAIN_ITERATIONS = int(os.environ.get("BLOCKCHAIN_ITERATIONS", "50"))
BLOCKCHAIN_TIMEOUT_SECONDS = int(os.environ.get("BLOCKCHAIN_TIMEOUT_SECONDS", "300"))
MODEL_PRIMITIVE_ITERATIONS = int(os.environ.get("MODEL_PRIMITIVE_ITERATIONS", "500"))
MODEL_PAIRING_ITERATIONS = int(
    os.environ.get(
        "MODEL_PAIRING_ITERATIONS",
        str(min(MODEL_PRIMITIVE_ITERATIONS, 20)),
    )
)
PRE_TRIALS = int(os.environ.get("PRE_TRIALS", "5"))
BLOCKCHAIN_TRIALS = int(os.environ.get("BLOCKCHAIN_TRIALS", "3"))
CROSS_DOMAIN_RUNS = int(os.environ.get("CROSS_DOMAIN_RUNS", "3"))
MEASURE_BLOCKCHAIN = os.environ.get("MEASURE_BLOCKCHAIN", "1") != "0"

# System parameters
I_PRIME = 10
N_AA = 3
N_S = 5
C_M = 5

P256_P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
P256_A = -3
P256_B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B


def summarize(values):
    avg = sum(values) / len(values)
    variance = sum((value - avg) ** 2 for value in values) / len(values)
    return avg, variance ** 0.5


def timed_average(operation, iterations):
    start = time.perf_counter()
    for _ in range(iterations):
        operation()
    return ((time.perf_counter() - start) / iterations) * 1000


def toy_rlwe_mul():
    left = [
        int.from_bytes(os.urandom(2), "big") % RLWE_MODULUS
        for _ in range(RLWE_POLY_DEGREE)
    ]
    right = [
        int.from_bytes(os.urandom(2), "big") % RLWE_MODULUS
        for _ in range(RLWE_POLY_DEGREE)
    ]
    product = [0] * RLWE_POLY_DEGREE
    for i, left_coeff in enumerate(left):
        for j, right_coeff in enumerate(right):
            index = i + j
            term = left_coeff * right_coeff
            if index >= RLWE_POLY_DEGREE:
                index -= RLWE_POLY_DEGREE
                term = -term
            product[index] = (product[index] + term) % RLWE_MODULUS
    return product


def load_pq_kem():
    candidates = (
        "pqcrypto.kem.ml_kem_512",
        "pqcrypto.kem.kyber512",
    )
    for module_name in candidates:
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        if all(hasattr(module, name) for name in ("generate_keypair", "encrypt", "decrypt")):
            return module_name, module
    return None, None


def measure_lattice_primitive_cost(iterations):
    module_name, kem = load_pq_kem()
    if kem is None:
        raise RuntimeError(
            "Cannot measure lattice/RLWE primitive with a real library. "
            "Install pqcrypto, or remove Scheme [19] from near-real plots."
        )

    public_key, secret_key = kem.generate_keypair()

    def operation():
        ciphertext, shared_secret = kem.encrypt(public_key)
        recovered_secret = kem.decrypt(secret_key, ciphertext)
        if recovered_secret != shared_secret:
            raise RuntimeError(f"{module_name} KEM round-trip failed")
        return recovered_secret

    return timed_average(operation, iterations), f"measured_{module_name}_encaps_decaps"


def measure_pairing_if_available(iterations):
    if PairingGroup is not None:
        group = PairingGroup("SS512")
        counter = 1

        def operation():
            nonlocal counter
            g = group.random(G1)
            h = group.random(G1)
            a = group.init(ZR, counter)
            b = group.init(ZR, counter + 1)
            counter += 2
            return charm_pair(g ** a, h ** b)

        return timed_average(operation, iterations), "measured_charm_crypto_pairing_ss512"

    if bls_pairing is not None:
        counter = 1

        def operation():
            nonlocal counter
            point_g1 = bls_multiply(BLS_G1, counter)
            point_g2 = bls_multiply(BLS_G2, counter + 1)
            counter += 2
            return bls_final_exponentiate(bls_pairing(point_g2, point_g1, False))

        return timed_average(operation, iterations), "measured_py_ecc_optimized_bls12_381_pairing"

    return None, None


def p256_point_add(left, right):
    if left is None:
        return right
    if right is None:
        return left
    x1, y1 = left
    x2, y2 = right
    if x1 == x2 and (y1 + y2) % P256_P == 0:
        return None
    if left == right:
        numerator = (3 * x1 * x1 + P256_A) % P256_P
        denominator = pow(2 * y1, -1, P256_P)
    else:
        numerator = (y2 - y1) % P256_P
        denominator = pow((x2 - x1) % P256_P, -1, P256_P)
    slope = (numerator * denominator) % P256_P
    x3 = (slope * slope - x1 - x2) % P256_P
    y3 = (slope * (x1 - x3) - y1) % P256_P
    return x3, y3


def measure_ecc_point_add(iterations):
    if bn128_add is None:
        raise RuntimeError(
            "Cannot measure ECC point addition with a real library. "
            "Install py_ecc, or remove Scheme [33] from near-real plots."
        )

    accumulator = bn128_multiply(BN128_G1, 2)
    addend = bn128_multiply(BN128_G1, 3)

    def operation():
        nonlocal accumulator
        accumulator = bn128_add(accumulator, addend)
        return accumulator

    return timed_average(operation, iterations), "measured_py_ecc_optimized_bn128_point_add"


def measure_token_transform_cost(iterations):
    delegator_key = ec.generate_private_key(ec.SECP256R1())
    recipient_key = ec.generate_private_key(ec.SECP256R1())
    capsule_key = ec.generate_private_key(ec.SECP256R1())
    capsule_public = capsule_key.public_key()
    delegation_token = os.urandom(64)
    signature = delegator_key.sign(delegation_token, ec.ECDSA(hashes.SHA256()))
    data_key = os.urandom(32)

    def operation():
        delegator_key.public_key().verify(
            signature, delegation_token, ec.ECDSA(hashes.SHA256())
        )
        shared_secret = recipient_key.exchange(ec.ECDH(), capsule_public)
        wrap_key = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=None,
            info=b"cross-domain-token-transform",
        ).derive(shared_secret)
        nonce = os.urandom(12)
        return AESGCM(wrap_key).encrypt(nonce, data_key, delegation_token)

    return timed_average(operation, iterations)


def measure_model_primitive_costs(
    iterations=MODEL_PRIMITIVE_ITERATIONS,
    pairing_iterations=MODEL_PAIRING_ITERATIONS,
):
    """
    Calibrate formula-model primitive costs with real local operations.

    This benchmark will fails when a required primitive cannot be
    measured locally.
    """
    curve = ec.SECP256R1()
    scalar = 1
    modulus = (1 << 521) - 1
    exponent = 2

    def ecc_scalar_mult():
        nonlocal scalar
        private_key = ec.derive_private_key(scalar, curve)
        scalar += 1
        return private_key.public_key().public_numbers()

    def group_exp():
        nonlocal exponent
        result = pow(5, exponent, modulus)
        exponent += 1
        return result

    measured_costs = {
        "T_ECM": timed_average(ecc_scalar_mult, iterations),
        "T_E": timed_average(group_exp, iterations),
        "T_ET": measure_token_transform_cost(iterations),
        "T_H": timed_average(lambda: hashes.Hash(hashes.SHA256()).finalize(), iterations),
    }
    sources = {
        "T_ECM": "measured_cryptography_secp256r1_scalar_mult",
        "T_E": "measured_python_pow_mod_p521",
        "T_ET": "measured_cryptography_ecdsa_ecdh_hkdf_aesgcm_token_transform",
        "T_H": "measured_cryptography_sha256_empty_digest",
    }
    unavailable = {}

    try:
        lattice_cost, lattice_source = measure_lattice_primitive_cost(iterations)
        measured_costs["T_MUL_RQ"] = lattice_cost
        sources["T_MUL_RQ"] = lattice_source
    except RuntimeError as exc:
        unavailable["T_MUL_RQ"] = str(exc)

    try:
        point_add_cost, point_add_source = measure_ecc_point_add(iterations)
        measured_costs["T_ECA"] = point_add_cost
        sources["T_ECA"] = point_add_source
    except RuntimeError as exc:
        unavailable["T_ECA"] = str(exc)

    pairing_cost, pairing_source = measure_pairing_if_available(pairing_iterations)
    if pairing_cost is None:
        unavailable["T_P"] = (
            "Cannot measure T_P pairing operation. Install Charm-Crypto or py_ecc, "
            "or omit pairing-based schemes from zero-fabrication plots."
        )
    else:
        measured_costs["T_P"] = pairing_cost
        sources["T_P"] = pairing_source
    return measured_costs, sources, unavailable


def percentile(values, percentile_value):
    sorted_values = sorted(values)
    index = math.ceil((percentile_value / 100) * len(sorted_values)) - 1
    index = max(0, min(len(sorted_values) - 1, index))
    return sorted_values[index]


def summarize_optional_details(details):
    summary = {}
    numeric_keys = set()
    for detail in details:
        numeric_keys.update(
            key for key, value in detail.items()
            if isinstance(value, (int, float))
        )
    for key in numeric_keys:
        values = [
            detail[key] for detail in details
            if isinstance(detail.get(key), (int, float))
        ]
        if values:
            summary[key] = sum(values) / len(values)
    for detail in details:
        if detail.get("backend"):
            summary["backend"] = detail["backend"]
            break
        if detail.get("source"):
            summary["backend"] = detail["source"]
            break
    return summary


def command_output(command):
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=True,
        )
        return completed.stdout.strip()
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "N/A"


def collect_environment_metadata():
    node_version = command_output(["node", "-v"])
    npm_version = command_output(["npm", "-v"])
    return {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "processor": platform.processor() or "N/A",
        "python_version": sys.version.split()[0],
        "node_version": node_version,
        "npm_version": npm_version,
        "pre_iterations": PRE_ITERATIONS,
        "pre_trials": PRE_TRIALS,
        "blockchain_iterations": BLOCKCHAIN_ITERATIONS,
        "blockchain_trials": BLOCKCHAIN_TRIALS,
    }


def measure_proxy_pre_like_cost(iterations=PRE_ITERATIONS):
    """
    Measure a real proxy-side crypto workload used as T_PRE.

    This is not a full PRE protocol implementation. It measures the dominant
    proxy-side operations we use to approximate a PRE transformation: validating
    a delegation signature, deriving a shared ECC secret, deriving a wrap key,
    and wrapping a short data-encryption key with AES-GCM.
    """
    delegator_key = ec.generate_private_key(ec.SECP256R1())
    recipient_key = ec.generate_private_key(ec.SECP256R1())
    capsule_key = ec.generate_private_key(ec.SECP256R1())
    capsule_public = capsule_key.public_key()
    delegation_token = os.urandom(64)
    signature = delegator_key.sign(delegation_token, ec.ECDSA(hashes.SHA256()))
    data_key = os.urandom(32)

    start = time.perf_counter()
    for index in range(iterations):
        delegator_key.public_key().verify(
            signature, delegation_token, ec.ECDSA(hashes.SHA256())
        )
        shared_secret = recipient_key.exchange(ec.ECDH(), capsule_public)
        wrap_key = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=None,
            info=b"cross-domain-pre-transform",
        ).derive(shared_secret)
        nonce = index.to_bytes(12, "big")
        AESGCM(wrap_key).encrypt(nonce, data_key, delegation_token)

    elapsed = time.perf_counter() - start
    return (elapsed / iterations) * 1000


def measure_blockchain_cost(iterations=BLOCKCHAIN_ITERATIONS):
    """Measure local blockchain cost with the bundled Ganache benchmark."""
    if not MEASURE_BLOCKCHAIN:
        raise RuntimeError(
            "MEASURE_BLOCKCHAIN=0 is not allowed for zero-fabrication results."
        )
    if shutil.which("node") is None:
        raise RuntimeError("Node.js not found; cannot measure T_BC.")

    script_path = ROOT_DIR / "blockchain_benchmark.js"
    if not script_path.exists():
        raise RuntimeError("blockchain_benchmark.js not found; cannot measure T_BC.")

    try:
        completed = subprocess.run(
            ["node", str(script_path), "--iterations", str(iterations)],
            cwd=ROOT_DIR,
            capture_output=True,
            text=True,
            check=True,
            timeout=BLOCKCHAIN_TIMEOUT_SECONDS,
        )
        result = json.loads(completed.stdout.strip())
        t_bc = (
            result["policy_read_ms"]
            + result["authorization_read_ms"]
            + result["audit_write_ms"]
        )
        return t_bc, f"ganache_{result['iterations']}_iterations", result
    except (subprocess.CalledProcessError, json.JSONDecodeError, KeyError) as exc:
        raise RuntimeError(f"Blockchain benchmark failed; cannot measure T_BC: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            "Blockchain benchmark timed out after "
            f"{BLOCKCHAIN_TIMEOUT_SECONDS} seconds. "
            "Try lowering BLOCKCHAIN_ITERATIONS/BLOCKCHAIN_TRIALS for a smoke run, "
            "or increase BLOCKCHAIN_TIMEOUT_SECONDS for a slower VM."
        ) from exc


def measure_proxy_pre_like_trials():
    values = [
        measure_proxy_pre_like_cost(PRE_ITERATIONS)
        for _ in range(PRE_TRIALS)
    ]
    avg, std = summarize(values)
    return avg, std, values


def measure_blockchain_trials():
    values = []
    details = []
    source = None
    for trial_index in range(1, BLOCKCHAIN_TRIALS + 1):
        print(
            f"Measuring blockchain trial {trial_index}/{BLOCKCHAIN_TRIALS} "
            f"({BLOCKCHAIN_ITERATIONS} Ganache iterations)...",
            flush=True,
        )
        value, current_source, current_details = measure_blockchain_cost(
            BLOCKCHAIN_ITERATIONS
        )
        values.append(value)
        details.append(current_details)
        source = current_source
    avg, std = summarize(values)
    return avg, std, values, source, summarize_optional_details(details)


def scheme_19(l_value, costs, include_blockchain=False, t_bc=0):
    cost = (2 * l_value + 6) * costs["T_MUL_RQ"]
    if include_blockchain:
        cost += t_bc
    return cost


def scheme_20(_l_value, costs, include_blockchain=False, t_bc=0):
    cost = costs["T_ECM"] + C_M * costs["T_H"]
    if include_blockchain:
        cost += t_bc
    return cost


def scheme_22(l_value, costs, include_blockchain=False, t_bc=0):
    cost = (
        3 * I_PRIME * costs["T_P"]
        + I_PRIME * costs["T_E"]
        + 2 * I_PRIME * costs["T_ET"]
        + 2 * N_AA * costs["T_P"]
        + (3 * N_AA + l_value + N_S) * costs["T_E"]
        + 2 * N_AA * costs["T_ET"]
    )
    if include_blockchain:
        cost += t_bc
    return cost


def scheme_33(_l_value, costs, include_blockchain=False, t_bc=0):
    cost = 10 * costs["T_ECM"] + 3 * costs["T_ECA"] + 6 * costs["T_H"]
    if include_blockchain:
        cost += t_bc
    return cost


SCHEME_REQUIREMENTS = {
    "Scheme [19]": ("T_MUL_RQ",),
    "Scheme [20]": ("T_ECM", "T_H"),
    "Scheme [22]": ("T_P", "T_E", "T_ET"),
    "Scheme [33]": ("T_ECM", "T_ECA", "T_H"),
}

SCHEME_FUNCTIONS = {
    "Scheme [19]": scheme_19,
    "Scheme [20]": scheme_20,
    "Scheme [22]": scheme_22,
    "Scheme [33]": scheme_33,
}
SCHEME_INCLUDES_BLOCKCHAIN = {
    "Scheme [19]": True,
    "Scheme [20]": True,
    "Scheme [22]": False,
    "Scheme [33]": False,
}


def available_scheme_names(model_costs):
    return [
        scheme
        for scheme, requirements in SCHEME_REQUIREMENTS.items()
        if all(primitive in model_costs for primitive in requirements)
    ]


def unavailable_scheme_reasons(unavailable_primitives):
    reasons = {}
    for scheme, requirements in SCHEME_REQUIREMENTS.items():
        missing = [
            primitive for primitive in requirements
            if primitive in unavailable_primitives
        ]
        if missing:
            reasons[scheme] = {
                primitive: unavailable_primitives[primitive]
                for primitive in missing
            }
    return reasons


def build_rows(
    t_pre, t_pre_std, t_pre_p50, t_pre_p95,
    t_bc, t_bc_std, t_bc_p50, t_bc_p95,
    include_blockchain, t_pre_source, t_bc_source, metadata, blockchain_details,
    model_costs, model_cost_sources, unavailable_primitives,
    evaluation_mode=None, ours_override=None,
):
    ours_cost = t_pre + t_bc if include_blockchain else t_pre
    if ours_override is not None:
        ours_cost = ours_override
    if evaluation_mode is None:
        evaluation_mode = "system_with_blockchain" if include_blockchain else "crypto_only"
    schemes = available_scheme_names(model_costs)
    skipped_schemes = unavailable_scheme_reasons(unavailable_primitives)
    cost_model = (
        "real_measured_primitives_and_formula"
        if not skipped_schemes
        else "partial_real_measured_primitives_and_formula"
    )

    rows = []
    for l_value in L_VALUES:
        row = {
            "l": l_value,
            "Ours": ours_cost,
            "evaluation_mode": evaluation_mode,
            "T_PRE": t_pre,
            "T_PRE_std": t_pre_std,
            "T_PRE_p50": t_pre_p50,
            "T_PRE_p95": t_pre_p95,
            "T_BC": t_bc,
            "T_BC_std": t_bc_std,
            "T_BC_p50": t_bc_p50,
            "T_BC_p95": t_bc_p95,
            "T_PRE_source": t_pre_source,
            "T_BC_source": t_bc_source,
            "model_primitive_iterations": MODEL_PRIMITIVE_ITERATIONS,
            "model_pairing_iterations": MODEL_PAIRING_ITERATIONS,
            "model_primitive_costs": json.dumps(model_costs, sort_keys=True),
            "model_primitive_sources": json.dumps(
                model_cost_sources, sort_keys=True
            ),
            "unavailable_primitives": json.dumps(unavailable_primitives, sort_keys=True),
            "skipped_schemes": json.dumps(skipped_schemes, sort_keys=True),
            "blockchain_inclusion_policy": json.dumps(
                {
                    "Ours": include_blockchain,
                    **{
                        scheme: include_blockchain and SCHEME_INCLUDES_BLOCKCHAIN[scheme]
                        for scheme in schemes
                    },
                },
                sort_keys=True,
            ),
            "cost_model": cost_model,
            "BC_policy_write": blockchain_details.get("policy_write_ms", ""),
            "BC_authorization_write": blockchain_details.get(
                "authorization_write_ms", ""
            ),
            "BC_policy_read": blockchain_details.get("policy_read_ms", ""),
            "BC_authorization_read": blockchain_details.get(
                "authorization_read_ms", ""
            ),
            "BC_audit_write": blockchain_details.get("audit_write_ms", ""),
            "BC_access_workflow": blockchain_details.get(
                "access_workflow_ms", ""
            ),
            "BC_access_workflow_p50": blockchain_details.get(
                "access_workflow_p50_ms", ""
            ),
            "BC_access_workflow_p95": blockchain_details.get(
                "access_workflow_p95_ms", ""
            ),
            "BC_contract_deploy": blockchain_details.get("deploy_ms", ""),
            "BC_iterations": blockchain_details.get("iterations", ""),
            "BC_backend": blockchain_details.get("backend", ""),
            **metadata,
        }
        for scheme in schemes:
            function = SCHEME_FUNCTIONS[scheme]
            row[scheme] = function(
                l_value,
                model_costs,
                include_blockchain and SCHEME_INCLUDES_BLOCKCHAIN[scheme],
                t_bc,
            )
        rows.append(row)
    return rows


def write_csv(rows, filename_prefix):
    OUTPUT_DIR.mkdir(exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    output_path = OUTPUT_DIR / f"{filename_prefix}_{timestamp}.csv"

    with output_path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    return output_path


def run_benchmark_once(repeat_index, repeat_total, repeat_batch_id):
    metadata = collect_environment_metadata()
    metadata.update(
        {
            "repeat_batch_id": repeat_batch_id,
            "repeat_run_index": repeat_index,
            "repeat_total_runs": repeat_total,
        }
    )
    print(
        f"\nStarting repeat {repeat_index}/{repeat_total} "
        f"(batch {repeat_batch_id})",
        flush=True,
    )
    print("Measuring formula primitive costs...", flush=True)
    model_costs, model_cost_sources, unavailable_primitives = (
        measure_model_primitive_costs()
    )
    print("Measuring proposed PRE-like trials...", flush=True)
    t_pre, t_pre_std, t_pre_trials = measure_proxy_pre_like_trials()
    t_pre_p50 = percentile(t_pre_trials, 50)
    t_pre_p95 = percentile(t_pre_trials, 95)
    t_pre_source = (
        f"cryptography_pre_like_{PRE_ITERATIONS}_iterations_"
        f"{PRE_TRIALS}_trials"
    )
    try:
        print("Measuring blockchain trials...", flush=True)
        t_bc, t_bc_std, t_bc_trials, t_bc_source, blockchain_details = (
            measure_blockchain_trials()
        )
        t_bc_p50 = percentile(t_bc_trials, 50)
        t_bc_p95 = percentile(t_bc_trials, 95)
        blockchain_access_workflow = blockchain_details.get("access_workflow_ms", t_bc)
        e2e_access_cost = t_pre + blockchain_access_workflow
        blockchain_available = True
    except RuntimeError as exc:
        t_bc = 0
        t_bc_std = 0
        t_bc_trials = []
        t_bc_p50 = 0
        t_bc_p95 = 0
        t_bc_source = "not_measured_crypto_only"
        blockchain_details = {"backend": "not_measured", "error": str(exc)}
        e2e_access_cost = None
        blockchain_available = False

    crypto_rows = build_rows(
        t_pre, t_pre_std, t_pre_p50, t_pre_p95,
        t_bc, t_bc_std, t_bc_p50, t_bc_p95,
        include_blockchain=False, t_pre_source=t_pre_source,
        t_bc_source=t_bc_source, metadata=metadata,
        blockchain_details=blockchain_details,
        model_costs=model_costs,
        model_cost_sources=model_cost_sources,
        unavailable_primitives=unavailable_primitives,
    )
    crypto_output_path = write_csv(crypto_rows, "cross_domain_crypto_only")
    system_output_path = None
    e2e_output_path = None
    if blockchain_available:
        system_rows = build_rows(
            t_pre, t_pre_std, t_pre_p50, t_pre_p95,
            t_bc, t_bc_std, t_bc_p50, t_bc_p95,
            include_blockchain=True, t_pre_source=t_pre_source,
            t_bc_source=t_bc_source, metadata=metadata,
            blockchain_details=blockchain_details,
            model_costs=model_costs,
            model_cost_sources=model_cost_sources,
            unavailable_primitives=unavailable_primitives,
        )
        e2e_rows = build_rows(
            t_pre, t_pre_std, t_pre_p50, t_pre_p95,
            t_bc, t_bc_std, t_bc_p50, t_bc_p95,
            include_blockchain=True, t_pre_source=t_pre_source,
            t_bc_source=t_bc_source, metadata=metadata,
            blockchain_details=blockchain_details,
            model_costs=model_costs,
            model_cost_sources=model_cost_sources,
            unavailable_primitives=unavailable_primitives,
            evaluation_mode="prototype_access_workflow",
            ours_override=e2e_access_cost,
        )
        system_output_path = write_csv(system_rows, "cross_domain_system_with_blockchain")
        e2e_output_path = write_csv(e2e_rows, "cross_domain_e2e_access")

    print("\n" + "=" * 50)
    print(
        f"Cross-domain hybrid cost model "
        f"(repeat {repeat_index}/{repeat_total}, batch {repeat_batch_id})"
    )
    print("Formula primitive costs:")
    for name in sorted(model_costs):
        print(f"  {name}: {model_costs[name]:.6f} ms ({model_cost_sources[name]})")
    print(f"Model primitive iterations: {MODEL_PRIMITIVE_ITERATIONS}")
    print(f"Model pairing iterations: {MODEL_PAIRING_ITERATIONS}")
    if unavailable_primitives:
        print("Skipped unavailable primitives:")
        for name in sorted(unavailable_primitives):
            print(f"  {name}: {unavailable_primitives[name]}")
        print("Skipped schemes:")
        for scheme, reasons in unavailable_scheme_reasons(unavailable_primitives).items():
            print(f"  {scheme}: {', '.join(sorted(reasons))}")
    print(f"T_PRE: {t_pre:.4f} ± {t_pre_std:.4f} ms")
    print(f"T_PRE p50/p95: {t_pre_p50:.4f}/{t_pre_p95:.4f} ms")
    print(f"T_PRE source: {t_pre_source}")
    print(f"T_PRE trials: {[round(value, 4) for value in t_pre_trials]}")
    if blockchain_available:
        print(f"T_BC:  {t_bc:.4f} ± {t_bc_std:.4f} ms")
        print(f"T_BC p50/p95:  {t_bc_p50:.4f}/{t_bc_p95:.4f} ms")
        print(f"T_BC source:  {t_bc_source}")
        print(f"T_BC trials:  {[round(value, 4) for value in t_bc_trials]}")
        print(f"E2E access workflow: {e2e_access_cost:.4f} ms")
    else:
        print(f"T_BC skipped: {blockchain_details['error']}")
    print(f"Platform: {metadata['platform']} ({metadata['machine']})")
    print(f"Saved crypto-only CSV: {crypto_output_path}")
    if system_output_path:
        print(f"Saved system-with-blockchain CSV: {system_output_path}")
        print(f"Saved prototype access-workflow CSV: {e2e_output_path}")
    else:
        print("Skipped system/e2e CSVs because blockchain was not measured.")
    print("=" * 50)


def main():
    repeat_batch_id = f"batch_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    for repeat_index in range(1, CROSS_DOMAIN_RUNS + 1):
        run_benchmark_once(repeat_index, CROSS_DOMAIN_RUNS, repeat_batch_id)


if __name__ == "__main__":
    main()
