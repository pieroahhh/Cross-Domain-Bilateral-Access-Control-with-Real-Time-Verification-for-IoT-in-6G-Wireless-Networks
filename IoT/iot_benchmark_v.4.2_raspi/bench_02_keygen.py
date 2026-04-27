import os
import hashlib
import hmac
from bench_common import (
    measure_supported, print_system_info, save_results,
    ATTRIBUTE_COUNTS,
    format_metric, get_backend, run_operation_profile,
)


BACKEND = get_backend()



class Ref19_KeyGen:
    @staticmethod
    def table_iv_profile(num_attrs):
        return {
            "rlwe_operation": num_attrs,
        }

    def run(self, num_attrs):
        # SK = {K, K_i} where K_i = (a_i)^-1 * b * s_att_i^-1 + p*e''_i
        # One RLWE-level operation per user attribute
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)




class Ref20_KeyGen:
    @staticmethod
    def table_iv_profile(num_attrs):
        return {
            "ecc_point_mult": 1 + num_attrs,
        }

    def run(self, num_attrs):
        # SK_E generation with random r in Z_p and r_j per attribute
        # Device receives and stores per-attribute key material
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)



class Ref22_KeyGen:
    @staticmethod
    def table_iv_profile(num_attrs):
        return {
            "pairing_operation": 1 + num_attrs,
        }

    def run(self, num_attrs):
        # RK_{1,i} = g^alpha_j * H(GID)^beta_j * f(R_i)^k for each attribute
        # Each attribute requires a pairing-related exponentiation
        run_operation_profile(self.table_iv_profile(num_attrs), BACKEND)






def main():
    print_system_info("PHASE 2: KEY GENERATION BENCHMARK")
    print(f"{'Attrs':>6} | {'Ref [19]':>10} | {'Ref [20]':>10} | {'Ref [22]':>10}")
    print(f"{'':>6} | {'(ms)':>10} | {'(ms)':>10} | {'(ms)':>10}")
    print("-" * 45)

    r19  = Ref19_KeyGen()
    r20  = Ref20_KeyGen()
    r22  = Ref22_KeyGen()

    results = []
    for n in ATTRIBUTE_COUNTS:
        t_r19  = measure_supported(lambda: r19.run(n))
        t_r20  = measure_supported(lambda: r20.run(n))
        t_r22  = measure_supported(lambda: r22.run(n))

        row = {
            "num_attributes": n,
            "ref19_rlwe":   t_r19,
            "ref20_ssl":    t_r20,
            "ref22_tsmabe": t_r22,
        }
        results.append(row)
        print(f"{n:>6} | {format_metric(t_r19)} | {format_metric(t_r20)} | {format_metric(t_r22)}")

    print("-" * 45)
    save_results(results, "keygen")

if __name__ == "__main__":
    main()
