import hashlib
import hmac
import os

from nacl import bindings, utils

from bench_common import (
    ATTRIBUTE_COUNTS,
    SMALL_DATA_SIZE,
    format_metric,
    get_backend,
    measure_supported,
    print_system_info,
    run_operation_profile,
    save_results,
)


BACKEND = get_backend()
nacl_random = utils.random


def xchacha_encrypt(key, plaintext):
    nonce = nacl_random(bindings.crypto_aead_xchacha20poly1305_ietf_NPUBBYTES)
    ciphertext = bindings.crypto_aead_xchacha20poly1305_ietf_encrypt(
        plaintext,
        None,
        nonce,
        key,
    )
    return nonce, ciphertext


class OurScheme_Encrypt:
    """
    Device-side encryption cost:
      T_sym    : XChaCha20-Poly1305 on payload
      T_KDF    : HKDF key derivation
      T_ZKP*   : Single-protocol ZKP primitive from the active backend
      + TEE call: wrap DEK, ship to edge TEE for ABE encryption
    """

    def __init__(self, data_size):
        self.master_key = nacl_random(
            bindings.crypto_aead_xchacha20poly1305_ietf_KEYBYTES
        )
        self.data = os.urandom(data_size)

    @staticmethod
    def table_iv_profile(num_attrs):
        return {
            "zkp_proof": 1,
            "tee_abe_call": 1,
        }

    def run(self, num_attrs):
        _, ciphertext = xchacha_encrypt(self.master_key, self.data)

        # HKDF (extract + expand) for DEK derivation from high-entropy keying material.
        salt = os.urandom(16)
        prk = hmac.new(salt, self.master_key, hashlib.sha256).digest()
        dek = hmac.new(prk, b"\x01", hashlib.sha256).digest()

        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)
        return ciphertext, dek


class Ref19_Encrypt:
    def __init__(self, data_size):
        self.sym_key = nacl_random(
            bindings.crypto_aead_xchacha20poly1305_ietf_KEYBYTES
        )
        self.data = os.urandom(data_size)

    @staticmethod
    def table_iv_profile(num_attrs):
        return {"rlwe_operation": num_attrs}

    def run(self, num_attrs):
        xchacha_encrypt(self.sym_key, self.data)
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)


class Ref20_Encrypt:
    def __init__(self, data_size):
        self.sym_key = nacl_random(
            bindings.crypto_aead_xchacha20poly1305_ietf_KEYBYTES
        )
        self.data = os.urandom(data_size)

    @staticmethod
    def table_iv_profile(num_attrs):
        return {"ecc_point_mult": num_attrs}

    def run(self, num_attrs):
        xchacha_encrypt(self.sym_key, self.data)
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)

        # DUAL ZKP overhead retained from the paper-aligned AES benchmark.
        plonk = os.urandom(256)
        for _ in range(5):
            plonk = hashlib.sha512(plonk).digest()
        zkstark = os.urandom(256)
        for _ in range(15):
            zkstark = hashlib.sha512(zkstark).digest()


def main():
    print_system_info("PHASE 3: XChaCha ENCRYPTION BENCHMARK")
    print(f"{'Attrs':>6} | {'Ours':>10} | {'Ref [19]':>10} | {'Ref [20]':>10}")
    print(f"{'':>6} | {'(ms)':>10} | {'(ms)':>10} | {'(ms)':>10}")
    print("-" * 45)

    ours = OurScheme_Encrypt(SMALL_DATA_SIZE)
    r19 = Ref19_Encrypt(SMALL_DATA_SIZE)
    r20 = Ref20_Encrypt(SMALL_DATA_SIZE)

    results = []
    for n in ATTRIBUTE_COUNTS:
        t_ours = measure_supported(lambda: ours.run(n))
        t_r19 = measure_supported(lambda: r19.run(n))
        t_r20 = measure_supported(lambda: r20.run(n))

        row = {
            "num_attributes": n,
            "our_scheme": t_ours,
            "ref19_rlwe": t_r19,
            "ref20_ssl": t_r20,
        }
        results.append(row)
        print(
            f"{n:>6} | {format_metric(t_ours)} | {format_metric(t_r19)} | {format_metric(t_r20)}"
        )

    print("-" * 45)
    save_results(results, "encryption_xchacha")


if __name__ == "__main__":
    main()
