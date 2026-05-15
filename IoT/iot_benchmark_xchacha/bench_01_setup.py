import os
import hashlib
from bench_common import (
    measure_supported, print_system_info, save_results,
    ATTRIBUTE_COUNTS, format_metric, get_backend, run_operation_profile,
)


BACKEND = get_backend()



class OurScheme_Setup:
    def run(self, num_attrs):
        # Load public parameters (symmetric + hash primitives only on device)
        # ABE public params handled in TEE, not on device
        pp = os.urandom(64)
        _ = hashlib.sha256(pp).digest()
        # TEE attestation handshake (constant)
        _ = hashlib.sha256(pp + b"tee_init").digest()




class Ref19_Setup:
    @staticmethod
    def table_iv_profile(num_attrs):
        return {
            "rlwe_operation": 1 + num_attrs,
        }

    def run(self, num_attrs):
        # PK = a*beta + p*e, and PK_i = a_i + p*e_i for each attribute i in U
        # Device needs to store/process all system attribute public keys
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)




class Ref20_Setup:
    @staticmethod
    def table_iv_profile(num_attrs):
        return {
            "ecc_point_mult": 1 + num_attrs,
        }

    def run(self, num_attrs):
        # initializeTrustedAuthority + keyGetFuncGenerator
        # Device receives PK_AA, caches attribute hash map H(attr) for each attribute
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)



class Ref33_Setup:
    @staticmethod
    def table_iv_profile(num_attrs):
        return {
            "ecc_point_mult": 1,
        }

    def run(self, num_attrs):
        # KGC_A generates system parameters, device loads PK_a = sk_a * P_a
        # param_a = {G_A, q, P_a, H1, H2, PK_a}
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)
        # Hash function initialization
        _ = hashlib.sha256(os.urandom(64)).digest()



def main():
    print_system_info("PHASE 1: SYSTEM SETUP BENCHMARK")
    print(f"{'Attrs':>6} | {'Ours':>10} | {'Ref [19]':>10} | {'Ref [20]':>10} | {'Ref [33]':>10}")
    print(f"{'':>6} | {'(ms)':>10} | {'(ms)':>10} | {'(ms)':>10} | {'(ms)':>10}")
    print("-" * 65)

    ours = OurScheme_Setup()
    r19  = Ref19_Setup()
    r20  = Ref20_Setup()
    r33  = Ref33_Setup()

    results = []
    for n in ATTRIBUTE_COUNTS:
        t_ours = measure_supported(lambda: ours.run(n))
        t_r19  = measure_supported(lambda: r19.run(n))
        t_r20  = measure_supported(lambda: r20.run(n))
        t_r33  = measure_supported(lambda: r33.run(n))

        row = {
            "num_attributes": n,
            "our_scheme":   t_ours,
            "ref19_rlwe":   t_r19,
            "ref20_ssl":    t_r20,
            "ref33_bccg":   t_r33,
        }
        results.append(row)
        print(f"{n:>6} | {format_metric(t_ours)} | {format_metric(t_r19)} | "
              f"{format_metric(t_r20)} | {format_metric(t_r33)}")

    print("-" * 65)
    save_results(results, "setup")

if __name__ == "__main__":
    main()
