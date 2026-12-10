from datetime import date, timedelta

from django.test import SimpleTestCase

from analytics.dashboard import (
    _historical_demand_comparisons,
    _weekly_confirmed_series,
    evaluate_demand_forecast,
)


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

    def test_seasonal_naive_is_scored_against_the_same_holdout_baseline(self):
        series = [0, 10, 0, 10] * 4
        result = evaluate_demand_forecast(
            series, [str(i) for i in range(len(series))], date(2026, 12, 9),
        )
        self.assertEqual(result['selected_model'], 'seasonal_naive_lag4')
        self.assertEqual(result['mae'], 0.0)
        self.assertEqual(result['baseline_mae'], 5.0)
        self.assertEqual(result['wape'], 0.0)
        self.assertEqual(result['reliability'], 'High')

    def test_insufficient_history(self):
        result = evaluate_demand_forecast([1, 2, 3], ['a', 'b', 'c'], date(2026, 12, 9))
        self.assertEqual(result['selected_model'], 'insufficient_data')
        self.assertEqual(result['reliability'], 'Low')
        self.assertEqual(result['holdout_n'], 0)
        self.assertEqual(result['forecast_30_day'], 8.6)
        self.assertEqual(result['forecast_90_day'], 25.7)
        self.assertIsNone(result['horizon_points'][0]['lower'])

    def test_exact_horizon_totals_are_weighted_from_weekly_forecasts(self):
        result = evaluate_demand_forecast([10] * 16, [str(i) for i in range(16)], date(2026, 12, 9))
        self.assertEqual(result['forecast_30_day'], 42.9)
        self.assertEqual(result['forecast_90_day'], 128.6)
        self.assertEqual(len(result['horizon_points']), 13)
        self.assertTrue(all(point['forecast'] == 10 for point in result['horizon_points']))
        self.assertIsNotNone(result['horizon_points'][0]['lower'])

    def test_empty_and_single_point_history_do_not_claim_evaluation_or_intervals(self):
        empty = evaluate_demand_forecast([], [], date(2026, 12, 9))
        self.assertIsNone(empty['forecast_30_day'])
        self.assertIsNone(empty['forecast_90_day'])
        self.assertEqual(empty['horizon_points'], [])

        single = evaluate_demand_forecast([7], ['2026-12-09'], date(2026, 12, 9))
        self.assertEqual(single['forecast_30_day'], 30.0)
        self.assertEqual(single['forecast_90_day'], 90.0)
        self.assertEqual(single['reliability'], 'Low')
        self.assertIsNone(single['horizon_points'][0]['upper'])

    def test_historical_comparisons_require_sufficient_coverage(self):
        today = date(2026, 12, 9)
        rows = [
            {'reservation_date': today - timedelta(days=100)},
            {'reservation_date': today - timedelta(days=29)},
            {'reservation_date': today - timedelta(days=10)},
            {'reservation_date': today - timedelta(days=89)},
            {'reservation_date': today - timedelta(days=50)},
        ]
        comparison_30, comparison_90 = _historical_demand_comparisons(rows, today, 3.0, 4.0)
        self.assertEqual(comparison_30['historical_count'], 2)
        self.assertEqual(comparison_30['change_percent'], 50.0)
        self.assertEqual(comparison_90['historical_count'], 4)
        self.assertEqual(comparison_90['change_percent'], 0.0)

        insufficient, _ = _historical_demand_comparisons(
            [{'reservation_date': today}], today, 3.0, 4.0,
        )
        self.assertIsNone(insufficient)

    def test_weekly_series_uses_fixed_seven_day_periods_and_labels(self):
        today = date(2026, 12, 9)
        history_start = today - timedelta(days=27)
        first_period = today - timedelta(days=20)
        rows = [
            {'reservation_date': first_period + timedelta(days=7)},
            {'reservation_date': today},
        ]
        counts, labels = _weekly_confirmed_series(rows, history_start, today)
        self.assertEqual(counts, [0, 1, 1])
        self.assertEqual(labels[0], first_period.isoformat())
        self.assertEqual(labels[-1], (first_period + timedelta(days=14)).isoformat())

    def test_wape_undefined_when_holdout_is_zero(self):
        series = [5, 5, 5, 5, 5, 5, 5, 0, 0]
        result = evaluate_demand_forecast(series, [str(i) for i in range(len(series))], date(2026, 12, 9))
        self.assertEqual(result['reliability'], 'Low')
