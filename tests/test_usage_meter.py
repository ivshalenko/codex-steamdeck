import tempfile
import unittest
from pathlib import Path

import usage_meter as meter


def codex(thread, turn, total, last):
    def part(value):
        return {'inputTokens': value - 1, 'outputTokens': 1, 'totalTokens': value}
    return {'threadId': thread, 'turnId': turn, 'tokenUsage': {'total': part(total), 'last': part(last)}}


class UsageMeterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name)

    def row(self, service):
        return meter.snapshot(state_dir=self.state)[service]

    def test_unreported_values_stay_unknown(self):
        meter.record_openai('custom:x', {'choices': []}, 'https://api.example.com/v1', state_dir=self.state)
        row = self.row('custom:x')
        self.assertEqual(row['requests'], 1)
        self.assertIsNone(row['input_tokens'])
        self.assertIsNone(row['cost_usd'])
        self.assertEqual(meter.summary(row).count('неизвестно'), 3)

    def test_cost_only_from_openrouter_and_partial_is_marked(self):
        result = {'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15, 'cost': 0.002}}
        meter.record_openai('custom:other', result, 'https://openrouter.ai.evil.example/v1', state_dir=self.state)
        meter.record_openai('custom:or', result, 'https://openrouter.ai/api/v1', state_dir=self.state)
        meter.record_openai('deepseek', result, state_dir=self.state)
        meter.record_openai('deepseek', {}, state_dir=self.state)
        self.assertIsNone(self.row('custom:other')['cost_usd'])
        self.assertEqual(self.row('custom:or')['cost_usd'], 0.002)
        row = self.row('deepseek')
        self.assertEqual((row['requests'], row['input_tokens']), (2, 10))
        self.assertIn('cost_usd', row['partial'])
        self.assertIn('≥$0.0020', meter.summary(row))

    def test_claude_includes_cache_and_marks_estimate(self):
        meter.record_claude({'total_cost_usd': 0.01, 'usage': {
            'input_tokens': 2, 'cache_read_input_tokens': 100, 'cache_creation_input_tokens': 8,
            'output_tokens': 5}}, state_dir=self.state)
        row = self.row('claude')
        self.assertEqual((row['input_tokens'], row['total_tokens'], row['cost_usd']), (110, 115, 0.01))
        self.assertIn('оценка CLI', meter.summary(row))

    def test_codex_duplicates_and_history_are_not_counted_twice(self):
        feed = lambda method, params: meter.record_codex(method, params, state_dir=self.state)
        usage = 'thread/tokenUsage/updated'
        feed(usage, codex('t', 'a', total=5000, last=100))  # older history is not counted
        feed(usage, codex('t', 'a', total=5000, last=100))
        feed(usage, codex('t', 'a', total=5300, last=300))
        done = {'threadId': 't', 'turn': {'id': 'a'}}
        self.assertTrue(feed('turn/completed', done))
        self.assertFalse(feed('turn/completed', done))
        row = self.row('codex')
        self.assertEqual((row['requests'], row['total_tokens'], row['cost_usd'], row['partial']), (1, 400, None, []))
        feed('turn/completed', {'threadId': 't', 'turn': {'id': 'b'}})
        self.assertIn('total_tokens', self.row('codex')['partial'])
        self.assertFalse(feed('item/started', {}))

    def test_bad_data_never_raises(self):
        for value in (None, 'x', [], {'usage': 'x'}, {'usage': {'prompt_tokens': -1, 'cost': float('nan')}}):
            meter.record_openai('deepseek', value, state_dir=self.state)
            meter.record_claude(value, state_dir=self.state)
        self.assertIsNone(self.row('deepseek')['input_tokens'])
        self.assertIsNone(self.row('deepseek')['cost_usd'])
        self.assertFalse(meter.record_codex('turn/completed', None, state_dir=self.state))
        blocker = self.state / 'file'
        blocker.write_text('')
        self.assertFalse(meter.record('x', state_dir=blocker / 'sub'))

    def test_reset(self):
        meter.record('a', state_dir=self.state)
        meter.record('b', state_dir=self.state)
        meter.reset('a', state_dir=self.state)
        self.assertEqual(list(meter.snapshot(state_dir=self.state)), ['b'])
        meter.reset(state_dir=self.state)
        self.assertEqual(meter.snapshot(state_dir=self.state), {})


if __name__ == '__main__':
    unittest.main()
