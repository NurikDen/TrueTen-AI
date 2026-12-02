import unittest

from experiments.report_results import exact_sign_test, paired_counts


class PairedSignTestTests(unittest.TestCase):
    def test_paired_counts_ignore_ties_and_classify_direction(self):
        self.assertEqual(paired_counts([1.0, 3.0, 2.0], [2.0, 2.0, 2.0]),
                         (1, 1, 1))

    def test_exact_two_sided_sign_test(self):
        self.assertAlmostEqual(exact_sign_test(5, 0), 0.0625)
        self.assertAlmostEqual(exact_sign_test(6, 0), 0.03125)
        self.assertAlmostEqual(exact_sign_test(0, 6), 0.03125)
        self.assertEqual(exact_sign_test(3, 3), 1.0)
        self.assertEqual(exact_sign_test(0, 0), 1.0)


if __name__ == "__main__":
    unittest.main()
