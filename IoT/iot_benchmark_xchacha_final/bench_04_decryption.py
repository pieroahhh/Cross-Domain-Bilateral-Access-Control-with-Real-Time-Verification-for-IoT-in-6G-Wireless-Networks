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


def xchacha_decrypt(ciphertext, key, nonce):
    """XChaCha20-Poly1305 decryption primitive used for T_sym."""
    return bindings.crypto_aead_xchacha20poly1305_ietf_decrypt(
        ciphertext,
        None,
        nonce,
        key,
    )


class OurScheme_Decrypt:
    def __init__(self, data_size):
        self.key = nacl_random(bindings.crypto_aead_xchacha20poly1305_ietf_KEYBYTES)
        plaintext = os.urandom(data_size)
        self.nonce, self.ciphertext = xchacha_encrypt(self.key, plaintext)

    @staticmethod
    def table_iv_profile(num_attrs):
        return {
            "group_exponentiation": num_attrs,
            "hash_check": num_attrs,
        }

    def run(self, num_attrs):
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)
        xchacha_decrypt(self.ciphertext, self.key, self.nonce)


class Ref19_Decrypt:
    def __init__(self, data_size):
        self.key = nacl_random(bindings.crypto_aead_xchacha20poly1305_ietf_KEYBYTES)
        plaintext = os.urandom(data_size)
        self.nonce, self.ciphertext = xchacha_encrypt(self.key, plaintext)

    @staticmethod
    def table_iv_profile(num_attrs):
        return {
            "rlwe_operation": 4 * num_attrs + 2,
        }

    def run(self, num_attrs):
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)
        xchacha_decrypt(self.ciphertext, self.key, self.nonce)


class Ref20_Decrypt:
    def __init__(self, data_size):
        self.key = nacl_random(bindings.crypto_aead_xchacha20poly1305_ietf_KEYBYTES)
        plaintext = os.urandom(data_size)
        self.nonce, self.ciphertext = xchacha_encrypt(self.key, plaintext)

    @staticmethod
    def table_iv_profile(num_attrs):
        return {
            "ecc_point_mult": num_attrs,
        }

    def run(self, num_attrs):
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)
        xchacha_decrypt(self.ciphertext, self.key, self.nonce)


class Ref22_Decrypt:
    def __init__(self, data_size):
        self.key = nacl_random(bindings.crypto_aead_xchacha20poly1305_ietf_KEYBYTES)
        plaintext = os.urandom(data_size)
        self.nonce, self.ciphertext = xchacha_encrypt(self.key, plaintext)

    @staticmethod
    def table_iv_profile(num_attrs):
        return {
            "pairing_operation": 3 * num_attrs,
            "group_exponentiation": 3 * num_attrs,
        }

    def run(self, num_attrs):
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)
        xchacha_decrypt(self.ciphertext, self.key, self.nonce)


def main():
    print_system_info("PHASE 4: XChaCha DECRYPTION BENCHMARK")
    print(
        "Formulas (Table IV):\n"
        "  Ours    : T_sym + n_r(T_E + T_H)\n"
        "  Ref [19]: T_sym + (4|X| + 2)*T_mul\n"
        "  Ref [20]: n_r*T_E + T_sym\n"
        "  Ref [22]: 3|I'|*T_P + |I'|*T_E + 2|I'|*T_ET\n"
        "  Ref [33]: excluded - no data decryption phase\n"
    )
    print(
        f"{'Attrs':>6} | {'Ours':>10} | {'Ref [19]':>10} | {'Ref [20]':>10} | {'Ref [22]':>10}"
    )
    print(f"{'':>6} | {'(ms)':>10} | {'(ms)':>10} | {'(ms)':>10} | {'(ms)':>10}")
    print("-" * 60)

    ours = OurScheme_Decrypt(SMALL_DATA_SIZE)
    r19 = Ref19_Decrypt(SMALL_DATA_SIZE)
    r20 = Ref20_Decrypt(SMALL_DATA_SIZE)
    r22 = Ref22_Decrypt(SMALL_DATA_SIZE)

    results = []
    for n in ATTRIBUTE_COUNTS:
        t_ours = measure_supported(lambda: ours.run(n))
        t_r19 = measure_supported(lambda: r19.run(n))
        t_r20 = measure_supported(lambda: r20.run(n))
        t_r22 = measure_supported(lambda: r22.run(n))

        row = {
            "num_attributes": n,
            "our_scheme": t_ours,
            "ref19_rlwe": t_r19,
            "ref20_ssl": t_r20,
            "ref22_ts_mabe": t_r22,
        }
        results.append(row)
        print(
            f"{n:>6} | {format_metric(t_ours)} | {format_metric(t_r19)} | {format_metric(t_r20)} | {format_metric(t_r22)}"
        )

    print("-" * 60)
    save_results(results, "decryption")


if __name__ == "__main__":
    main()
