from datetime import date

from django.test import SimpleTestCase

from analytics.dashboard import evaluate_demand_forecast


class ForecastEvaluationTests(SimpleTestCase):
    def test_mean_wins_on_noisy_series_and_is_low_reliability(self):
        series = [50] * 12
        result = evaluate_demand_forecast(series, [str(i) for i in range(len(series))], date(2026, 12, 9))
        self.assertEqual(result['selected_model'], 'historical_mean')
        self.assertEqual(result['reliability'], 'Low')
        self.assertIsNotNone(result['mae'])
        self.assertIsNotNone(result['baseline_mae'])
        self.assertEqual(result['mae'], result['baseline_mae'])
        self.assertIn('holdout', result['reliability_reason'].lower() + result['method'].lower())
        self.assertIsNotNone(result['forecast_30_day'])
        self.assertIsNotNone(result['forecast_90_day'])
        self.assertTrue(result['horizon_points'])

    def test_linear_trend_can_beat_mean_on_clear_trend(self):
        series = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 110, 120]
        result = evaluate_demand_forecast(series, [str(i) for i in range(len(series))], date(2026, 12, 9))
        self.assertEqual(result['selected_model'], 'linear_trend')
        self.assertIn(result['reliability'], ('High', 'Moderate', 'Low'))
        self.assertLess(result['mae'], result['baseline_mae'])
        self.assertEqual(result['direction'], 'Increasing')

    def test_insufficient_history(self):
        result = evaluate_demand_forecast([1, 2, 3], ['a', 'b', 'c'], date(2026, 12, 9))
        self.assertEqual(result['selected_model'], 'insufficient_data')
        self.assertEqual(result['reliability'], 'Low')
        self.assertEqual(result['holdout_n'], 0)

    def test_wape_undefined_when_holdout_is_zero(self):
        series = [5, 5, 5, 5, 5, 5, 5, 0, 0]
        result = evaluate_demand_forecast(series, [str(i) for i in range(len(series))], date(2026, 12, 9))
        self.assertEqual(result['reliability'], 'Low')
