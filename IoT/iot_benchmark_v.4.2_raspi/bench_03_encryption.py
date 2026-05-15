import os
import hashlib
import hmac

try:
    from nacl.secret import SecretBox
    from nacl import utils
except ImportError:
    SecretBox = None
    utils = None

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from bench_common import (
    measure_supported, print_system_info, save_results,
    ATTRIBUTE_COUNTS, SMALL_DATA_SIZE,
    format_metric, get_backend, run_operation_profile,
)


HAVE_NACL = SecretBox is not None and utils is not None
nacl_random = utils.random if HAVE_NACL else None
BACKEND = get_backend()



class OurScheme_Encrypt:
    """
    Device-side encryption cost:
      T_sym    : XSalsa20-Poly1305 via PyNaCl SecretBox (or AES-GCM fallback)
                 on payload
      T_KDF    : HKDF key derivation
      T_ZKP*   : Single-protocol ZKP primitive from the active backend
      + TEE call: wrap DEK, ship to edge TEE for ABE encryption
    """
    def __init__(self, data_size):
        if HAVE_NACL:
            self.master_key = nacl_random(32)
            self.box = SecretBox(self.master_key)
        else:
            self.master_key = os.urandom(32)
            self.aesgcm = AESGCM(self.master_key)
        self.data = os.urandom(data_size)

    @staticmethod
    def table_iv_profile(num_attrs):
        return {
            "zkp_proof": 1,
            "tee_abe_call": 1,
        }

    def run(self, num_attrs):
        # 1) T_sym — symmetric payload encryption
        if HAVE_NACL:
            ciphertext = self.box.encrypt(self.data)
        else:
            nonce = os.urandom(12)
            ciphertext = self.aesgcm.encrypt(nonce, self.data, None)

        # 2) T_KDF — HKDF (HMAC-Extract + HMAC-Expand)
        # NOT PBKDF2 — input is already high-entropy, no password stretching
        # needed. HKDF is the correct primitive per RFC 5869.
        salt = os.urandom(16)
        prk = hmac.new(salt, self.master_key, hashlib.sha256).digest()
        dek = hmac.new(prk, b"\x01", hashlib.sha256).digest()

        # 3) T_ZKP* + 4) TEE call.
        # In hybrid/real-python mode zkp_proof is a real Schnorr proof;
        # the CSV metadata records the selected backend source.
        # The TEE call is still a documented boundary proxy, not SGX/TrustZone.
        #    Constant cost regardless of num_attrs (TEE does the ABE work)
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)

        return ciphertext, dek




class Ref19_Encrypt:
   
    def __init__(self, data_size):
        self.sym_key = os.urandom(32)
        self.aesgcm = AESGCM(self.sym_key)
        self.data = os.urandom(data_size)

    @staticmethod
    def table_iv_profile(num_attrs):
        return {"rlwe_operation": num_attrs}

    def run(self, num_attrs):
        # Symmetric data encryption
        self.aesgcm.encrypt(os.urandom(12), self.data, None)

        # Per-attribute RLWE operations (online phase, on device)
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)



# REF [20] SSL-XIoMT — Partial CP-ABE + DUAL ZKP (PLONK + ZK-STARK)
class Ref20_Encrypt:
    def __init__(self, data_size):
        self.sym_key = os.urandom(32)
        self.aesgcm = AESGCM(self.sym_key)
        self.data = os.urandom(data_size)

    @staticmethod
    def table_iv_profile(num_attrs):
        return {"ecc_point_mult": num_attrs}

    def run(self, num_attrs):
        # AES-256-GCM
        self.aesgcm.encrypt(os.urandom(12), self.data, None)

        # Partial CP-ABE attribute preparation (done on device, not offloaded)
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)

        # DUAL ZKP — the key overhead vs our T_ZKP*
        # PLONK proof
        plonk = os.urandom(256)
        for _ in range(5):
            plonk = hashlib.sha512(plonk).digest()
        # ZK-STARK proof (heavier, trustless)
        zkstark = os.urandom(256)
        for _ in range(15):
            zkstark = hashlib.sha512(zkstark).digest()

# RUN
def main():
    print_system_info("PHASE 3: ENCRYPTION BENCHMARK")
    print(f"{'Attrs':>6} | {'Ours':>10} | {'Ref [19]':>10} | {'Ref [20]':>10}")
    print(f"{'':>6} | {'(ms)':>10} | {'(ms)':>10} | {'(ms)':>10}")
    print("-" * 45)

    ours = OurScheme_Encrypt(SMALL_DATA_SIZE)
    r19  = Ref19_Encrypt(SMALL_DATA_SIZE)
    r20  = Ref20_Encrypt(SMALL_DATA_SIZE)

    results = []
    for n in ATTRIBUTE_COUNTS:
        t_ours = measure_supported(lambda: ours.run(n))
        t_r19  = measure_supported(lambda: r19.run(n))
        t_r20  = measure_supported(lambda: r20.run(n))

        row = {
            "num_attributes": n,
            "our_scheme":   t_ours,
            "ref19_rlwe":   t_r19,
            "ref20_ssl":    t_r20,
        }
        results.append(row)
        print(f"{n:>6} | {format_metric(t_ours)} | {format_metric(t_r19)} | {format_metric(t_r20)}")

    print("-" * 45)
    save_results(results, "encryption")

if __name__ == "__main__":
    main()
