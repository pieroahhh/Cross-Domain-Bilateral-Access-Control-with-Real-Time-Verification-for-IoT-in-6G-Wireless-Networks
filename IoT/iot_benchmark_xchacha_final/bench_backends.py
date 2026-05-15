
#Backend implementations for benchmark primitives


import hashlib
import os

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

try:
    from charm.toolbox.pairinggroup import G1, ZR, PairingGroup, pair
except ImportError:
    G1 = None
    ZR = None
    PairingGroup = None
    pair = None

try:
    from py_ecc.optimized_bn128 import (
        G1 as PY_ECC_G1,
        G2 as PY_ECC_G2,
        curve_order as PY_ECC_CURVE_ORDER,
        final_exponentiate as py_ecc_final_exponentiate,
        multiply as py_ecc_multiply,
        pairing as py_ecc_pairing,
    )
except ImportError:
    PY_ECC_G1 = None
    PY_ECC_G2 = None
    PY_ECC_CURVE_ORDER = None
    py_ecc_final_exponentiate = None
    py_ecc_multiply = None
    py_ecc_pairing = None


RLWE_ROUNDS_PER_ATTR = 15
PAIRING_ROUNDS_PER_ATTR = 20
ECC_ROUNDS_PER_ATTR = 8
ABE_TEE_ROUNDS = 3
GROUP_EXP_ROUNDS_PER_ATTR = 12
RLWE_POLY_DEGREE = 16
RLWE_MODULUS = 12289
SCHNORR_P = int(
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD1"
    "29024E088A67CC74020BBEA63B139B22514A08798E3404DD"
    "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245"
    "E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3D"
    "C2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
    "83655D23DCA3AD961C62F356208552BB9ED529077096966D"
    "670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9"
    "DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
    "15728E5A8AACAA68FFFFFFFFFFFFFFFF",
    16,
)
SCHNORR_Q = (SCHNORR_P - 1) // 2
SCHNORR_G = 2


class BaseBenchmarkBackend:
    """Interface for benchmark primitive backends."""

    name = "base"
    operation_sources = {}

    def fallback_summary(self):
        return ""

    def rlwe_operation(self):
        raise NotImplementedError

    def pairing_operation(self):
        raise NotImplementedError

    def ecc_point_mult(self):
        raise NotImplementedError

    def tee_abe_call(self, num_attrs):
        raise NotImplementedError

    def group_exponentiation(self):
        raise NotImplementedError

    def hash_check(self):
        raise NotImplementedError

    def zkp_proof(self):
        raise NotImplementedError


class SimulatedBenchmarkBackend(BaseBenchmarkBackend):

    name = "simulated"
    operation_sources = {
        "rlwe_operation": "simulated_hash_loop_sha512",
        "pairing_operation": "simulated_hash_loop_sha512",
        "ecc_point_mult": "simulated_hash_loop_sha256",
        "tee_abe_call": "simulated_hash_loop_sha256",
        "group_exponentiation": "simulated_hash_loop_sha256",
        "hash_check": "real_sha256",
        "zkp_proof": "simulated_hash_loop_sha512",
    }

    def rlwe_operation(self):
        data = os.urandom(512)
        for _ in range(RLWE_ROUNDS_PER_ATTR):
            data = hashlib.sha512(data).digest()
        return data

    def pairing_operation(self):
        data = os.urandom(256)
        for _ in range(PAIRING_ROUNDS_PER_ATTR):
            data = hashlib.sha512(data).digest()
        return data

    def ecc_point_mult(self):
        data = os.urandom(128)
        for _ in range(ECC_ROUNDS_PER_ATTR):
            data = hashlib.sha256(data).digest()
        return data

    def tee_abe_call(self, num_attrs):
        # Placeholder for enclave boundary overhead from the device's view.
        data = os.urandom(64)
        for _ in range(ABE_TEE_ROUNDS):
            data = hashlib.sha256(data).digest()
        return data

    def group_exponentiation(self):
        data = os.urandom(128)
        for _ in range(GROUP_EXP_ROUNDS_PER_ATTR):
            data = hashlib.sha256(data).digest()
        return data

    def hash_check(self):
        data = os.urandom(64)
        return hashlib.sha256(data).digest()

    def zkp_proof(self):
        data = os.urandom(256)
        for _ in range(10):
            data = hashlib.sha512(data).digest()
        return data


class RealPythonBackend(BaseBenchmarkBackend):
    name = "real-python"
    operation_sources = {
        "rlwe_operation": f"toy_rlwe_negacyclic_poly_mul_n{RLWE_POLY_DEGREE}_q{RLWE_MODULUS}",
        "pairing_operation": "charm_crypto_or_py_ecc_pairing_if_installed",
        "ecc_point_mult": "cryptography_secp256r1_scalar_mult",
        "tee_abe_call": "proxy_tee_boundary_ecdsa_ecdh_hkdf_aesgcm",
        "group_exponentiation": "python_pow_mod_p521",
        "hash_check": "real_sha256",
        "zkp_proof": "real_schnorr_zkp_rfc3526_group14",
    }

    def __init__(self):
        self.operation_sources = dict(self.operation_sources)
        self.curve = ec.SECP256R1()
        self._ecc_scalar = 1
        self._field_base = 5
        self._field_exp = 2
        self._field_modulus = (1 << 521) - 1
        self._pairing_group = None
        self._pairing_exp = 1

        if PairingGroup is not None:
            # SS512 is a common supersingular pairing parameter exposed by
            # Charm-Crypto and is suitable for a concrete pairing benchmark.
            self._pairing_group = PairingGroup("SS512")
            self.operation_sources["pairing_operation"] = (
                "charm_crypto_pairing_ss512"
            )
        elif py_ecc_pairing is not None:
            self.operation_sources["pairing_operation"] = (
                "py_ecc_optimized_bn128_pairing"
            )
        self._tee_signer = ec.generate_private_key(self.curve)
        self._tee_peer = ec.generate_private_key(self.curve)
        self._tee_capsule = ec.generate_private_key(self.curve)
        self._tee_token = os.urandom(64)
        self._tee_signature = self._tee_signer.sign(
            self._tee_token, ec.ECDSA(hashes.SHA256())
        )
        self._tee_data_key = os.urandom(32)

    def _not_ready(self, primitive_name):
        raise NotImplementedError(
            f"{primitive_name} is not implemented for backend '{self.name}' yet."
        )

    def rlwe_operation(self):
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

        return b"".join(value.to_bytes(2, "big") for value in product)

    def pairing_operation(self):
        if self._pairing_group is not None:
            group = self._pairing_group
            g = group.random(G1)
            h = group.random(G1)
            a = group.init(ZR, self._pairing_exp)
            b = group.init(ZR, self._pairing_exp + 1)
            self._pairing_exp += 2

            left = g ** a
            right = h ** b
            result = pair(left, right)
            return group.serialize(result)

        if py_ecc_pairing is not None:
            scalar_a = 1 + self._pairing_exp % (PY_ECC_CURVE_ORDER - 1)
            scalar_b = 1 + (self._pairing_exp + 1) % (PY_ECC_CURVE_ORDER - 1)
            self._pairing_exp += 2

            left = py_ecc_multiply(PY_ECC_G1, scalar_a)
            right = py_ecc_multiply(PY_ECC_G2, scalar_b)
            result = py_ecc_final_exponentiate(py_ecc_pairing(right, left))
            return repr(result).encode("ascii")

        if self._pairing_group is None:
            raise NotImplementedError(
                "Pairing operation requires Charm-Crypto or py-ecc for backend "
                f"'{self.name}', but neither package is installed."
            )

    def ecc_point_mult(self):
        # Real ECC scalar multiplication using the curve generator:
        # public_key = scalar * G
        # We vary the scalar between calls to avoid reusing the exact same key.
        private_key = ec.derive_private_key(self._ecc_scalar, self.curve)
        self._ecc_scalar += 1
        public_numbers = private_key.public_key().public_numbers()
        return public_numbers.x.to_bytes(32, "big") + public_numbers.y.to_bytes(32, "big")

    def tee_abe_call(self, num_attrs):
        del num_attrs
        self._tee_signer.public_key().verify(
            self._tee_signature, self._tee_token, ec.ECDSA(hashes.SHA256())
        )
        shared_secret = self._tee_peer.exchange(
            ec.ECDH(), self._tee_capsule.public_key()
        )
        wrap_key = HKDF(
            algorithm=hashes.SHA256(),
            length=32,
            salt=None,
            info=b"iot-tee-abe-boundary-proxy",
        ).derive(shared_secret)
        return AESGCM(wrap_key).encrypt(
            os.urandom(12), self._tee_data_key, self._tee_token
        )

    def group_exponentiation(self):
        result = pow(self._field_base, self._field_exp, self._field_modulus)
        self._field_exp += 1
        return result.to_bytes(66, "big")

    def hash_check(self):
        return hashlib.sha256(os.urandom(64)).digest()

    def zkp_proof(self):
        secret = 2 + int.from_bytes(os.urandom(32), "big") % (SCHNORR_Q - 2)
        public = pow(SCHNORR_G, secret, SCHNORR_P)
        nonce = 2 + int.from_bytes(os.urandom(32), "big") % (SCHNORR_Q - 2)
        commitment = pow(SCHNORR_G, nonce, SCHNORR_P)
        challenge_input = (
            commitment.to_bytes(256, "big")
            + public.to_bytes(256, "big")
            + b"iot-zkp-proof"
        )
        challenge = int.from_bytes(
            hashlib.sha256(challenge_input).digest(), "big"
        ) % SCHNORR_Q
        response = (nonce + challenge * secret) % SCHNORR_Q

        left = pow(SCHNORR_G, response, SCHNORR_P)
        right = (commitment * pow(public, challenge, SCHNORR_P)) % SCHNORR_P
        if left != right:
            raise ValueError("Schnorr ZKP verification failed")
        return response


class HybridBenchmarkBackend(BaseBenchmarkBackend):
    name = "hybrid"

    def __init__(self):
        self.real = RealPythonBackend()
        self.simulated = SimulatedBenchmarkBackend()
        self.fallback_counts = {}
        self.operation_sources = dict(self.real.operation_sources)

    def _call(self, operation_name, *args):
        try:
            return getattr(self.real, operation_name)(*args)
        except NotImplementedError:
            self.fallback_counts[operation_name] = (
                self.fallback_counts.get(operation_name, 0) + 1
            )
            self.operation_sources[operation_name] = (
                f"{self.simulated.operation_sources[operation_name]}_fallback"
            )
            return getattr(self.simulated, operation_name)(*args)

    def fallback_summary(self):
        if not self.fallback_counts:
            return ""
        return ";".join(
            f"{name}:{count}" for name, count in sorted(self.fallback_counts.items())
        )

    def rlwe_operation(self):
        return self._call("rlwe_operation")

    def pairing_operation(self):
        return self._call("pairing_operation")

    def ecc_point_mult(self):
        return self._call("ecc_point_mult")

    def tee_abe_call(self, num_attrs):
        return self._call("tee_abe_call", num_attrs)

    def group_exponentiation(self):
        return self._call("group_exponentiation")

    def hash_check(self):
        return self._call("hash_check")

    def zkp_proof(self):
        return self._call("zkp_proof")


class RustBackend(BaseBenchmarkBackend):
    name = "rust"

    def _not_ready(self, primitive_name):
        raise NotImplementedError(
            f"{primitive_name} is not implemented for backend '{self.name}' yet."
        )

    def rlwe_operation(self):
        self._not_ready("RLWE operation")

    def pairing_operation(self):
        self._not_ready("Pairing operation")

    def ecc_point_mult(self):
        self._not_ready("ECC point multiplication")

    def tee_abe_call(self, num_attrs):
        self._not_ready("TEE ABE call")

    def group_exponentiation(self):
        self._not_ready("Group exponentiation")

    def hash_check(self):
        return hashlib.sha256(os.urandom(64)).digest()

    def zkp_proof(self):
        self._not_ready("ZKP proof")


def create_backend(name="simulated"):
    if name == "simulated":
        return SimulatedBenchmarkBackend()
    if name == "hybrid":
        return HybridBenchmarkBackend()
    if name == "real-python":
        return RealPythonBackend()
    if name == "rust":
        return RustBackend()
    raise ValueError(f"Unsupported benchmark backend: {name}")
