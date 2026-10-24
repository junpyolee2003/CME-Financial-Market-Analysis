"""Binary frozen-model direction: no broker calls or production writes."""
import unittest
import numpy as np
from tests.test_work15_signal_service_regression import service_module


class BinaryDirectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.choose = staticmethod(service_module().binary_model_direction)

    def test_net_model_compares_actual_long_short_scores(self):
        self.assertEqual(self.choose([[1.1, -0.2, 0.01]], 'net'), 'LONG')
        self.assertEqual(self.choose([[-0.4, 0.2, 0.99]], 'net'), 'SHORT')

    def test_direction_and_meta_use_classifier_probability(self):
        self.assertEqual(self.choose([[0, 0, 0.51]], 'direction'), 'LONG')
        self.assertEqual(self.choose([[0, 0, 0.49]], 'meta'), 'SHORT')

    def test_triple_uses_long_short_class_scores(self):
        self.assertEqual(self.choose([[0, 0, 0, 0, 0.3, 0.6]], 'triple'), 'SHORT')

    def test_tie_is_deterministic_and_never_hold(self):
        self.assertEqual(self.choose([[0., 0., 0.5]], 'net'), 'LONG')
        self.assertEqual(self.choose([[0., 0., 0.5]], 'direction'), 'LONG')

    def test_missing_or_invalid_inference_fails_without_a_direction(self):
        for prediction, task in [(np.array([[np.nan, 0., 0.5]]), 'net'),
                                 ([[1.]], 'net'),
                                 ([], 'net'),
                                 ([[1., 2., 3.]], 'unsupported')]:
            with self.subTest(task=task, prediction=str(prediction)):
                with self.assertRaises(ValueError):
                    self.choose(prediction, task)


if __name__ == '__main__':
    unittest.main()
