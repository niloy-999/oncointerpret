import random
import unittest

from pipeline.stages.normalize import classify_variant, normalize_allele, parse_key, variant_key


def make_fetch(seq: str):
    return lambda a, b: seq[max(a, 0):max(b, 0)]


class NormalizeExamples(unittest.TestCase):
    # 1-based: A1 C2 G3 T4 A5 A6 A7 A8 C9 G10 T11
    SEQ = "ACGTAAAACGT"

    def test_right_aligned_deletion_moves_left_to_anchor(self):
        self.assertEqual(normalize_allele(make_fetch(self.SEQ), 7, "AA", "A"), (4, "TA", "T"))

    def test_right_aligned_insertion_moves_left(self):
        self.assertEqual(normalize_allele(make_fetch(self.SEQ), 8, "A", "AA"), (4, "T", "TA"))

    def test_already_normalized_is_unchanged(self):
        self.assertEqual(normalize_allele(make_fetch(self.SEQ), 4, "TA", "T"), (4, "TA", "T"))

    def test_snv_unchanged(self):
        self.assertEqual(normalize_allele(make_fetch(self.SEQ), 9, "C", "T"), (9, "C", "T"))

    def test_mnv_with_shared_suffix_trims_to_snv(self):
        self.assertEqual(normalize_allele(make_fetch(self.SEQ), 8, "AC", "GC"), (8, "A", "G"))

    def test_mnv_with_shared_prefix_trims_to_snv(self):
        self.assertEqual(normalize_allele(make_fetch(self.SEQ), 5, "AAA", "AAT"), (7, "A", "T"))

    def test_padded_snv_trims(self):
        self.assertEqual(normalize_allele(make_fetch(self.SEQ), 3, "GT", "GA"), (4, "T", "A"))

    def test_contig_start_deletion_extends_right(self):
        pos, ref, alt = normalize_allele(make_fetch("AACGT"), 1, "AA", "A")
        self.assertEqual((pos, ref, alt), (1, "AA", "A"))

    def test_alt_equals_ref_rejected(self):
        with self.assertRaises(ValueError):
            normalize_allele(make_fetch(self.SEQ), 2, "C", "C")

    def test_classification(self):
        self.assertEqual(classify_variant("A", "G"), "SNV")
        self.assertEqual(classify_variant("AC", "GT"), "MNV")
        self.assertEqual(classify_variant("TA", "T"), "DEL")
        self.assertEqual(classify_variant("T", "TAA"), "INS")
        self.assertEqual(classify_variant("TA", "GCC"), "COMPLEX")

    def test_key_roundtrip(self):
        k = variant_key("GRCh38", "chr17", 100, "C", "T")
        self.assertEqual(k, "GRCh38:chr17:100:C:T")
        self.assertEqual(parse_key(k)["pos"], 100)


class NormalizeBruteForceOracle(unittest.TestCase):
    """Independent oracle: the normalized indel must be the LEFTMOST representation producing the same haplotype."""

    @staticmethod
    def hap_del(seq, p0, length):
        return seq[:p0] + seq[p0 + length:]

    @staticmethod
    def hap_ins(seq, p0, ins):
        return seq[:p0] + ins + seq[p0:]

    def test_random_deletions_and_insertions_in_repeats(self):
        rng = random.Random(1234)
        for trial in range(1500):
            alphabet = rng.choice(["AC", "ACG", "ACGT"])
            n = rng.randint(14, 40)
            seq = "".join(rng.choice(alphabet) for _ in range(n))
            fetch = make_fetch(seq)
            if rng.random() < 0.5:  # deletion of L bases starting at 0-based p0 (anchor = p0-1), VCF style, deliberately right-shifted
                L = rng.randint(1, 4)
                p0 = rng.randint(1, n - L - 1)
                # shift the representation as far RIGHT as possible (worst case for the normalizer)
                while p0 + L < n and seq[p0] == seq[p0 + L]:
                    p0 += 1
                hap = self.hap_del(seq, p0, L)
                anchor_pos1 = p0  # 1-based pos of anchor base seq[p0-1]
                ref, alt = seq[p0 - 1:p0 + L], seq[p0 - 1]
                got = normalize_allele(fetch, anchor_pos1, ref, alt)
                q = min(x for x in range(0, n - L + 1) if self.hap_del(seq, x, L) == hap)
                if q == 0:
                    # leftmost position is the contig start: representation is extended to the right
                    self.assertEqual(self.apply(seq, got), hap, (seq, got))
                    continue
                expected = (q, seq[q - 1:q + L], seq[q - 1])
                self.assertEqual(got, expected, (seq, ref, alt))
            else:  # insertion
                ins = "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 4)))
                p0 = rng.randint(1, n - 1)
                hap = self.hap_ins(seq, p0, ins)
                got = normalize_allele(fetch, p0, seq[p0 - 1], seq[p0 - 1] + ins)
                q = min(x for x in range(0, n + 1) if self.hap_ins(seq, x, hap[x:x + len(ins)]) == hap)
                if q == 0:
                    self.assertEqual(self.apply(seq, got), hap, (seq, got))
                    continue
                expected = (q, seq[q - 1], seq[q - 1] + hap[q:q + len(ins)])
                self.assertEqual(got, expected, (seq, p0, ins))

    @staticmethod
    def apply(seq, v):
        pos, ref, alt = v
        assert seq[pos - 1:pos - 1 + len(ref)] == ref, "ref mismatch in result"
        return seq[:pos - 1] + alt + seq[pos - 1 + len(ref):]

    def test_normalization_preserves_haplotype(self):
        rng = random.Random(99)
        for _ in range(800):
            seq = "".join(rng.choice("ACG") for _ in range(30))
            pos = rng.randint(2, 20)
            ref_len, alt_len = rng.randint(1, 4), rng.randint(1, 4)
            ref = seq[pos - 1:pos - 1 + ref_len]
            alt = "".join(rng.choice("ACG") for _ in range(alt_len))
            if ref == alt:
                continue
            got = normalize_allele(make_fetch(seq), pos, ref, alt)
            self.assertEqual(self.apply(seq, got), self.apply(seq, (pos, ref, alt)))


if __name__ == "__main__":
    unittest.main()
