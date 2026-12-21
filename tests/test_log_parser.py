# -*- coding: utf-8 -*-
"""日志解析: 配置的输入/输出长度优先于 AISBench 统计的平均长度"""
import csv
import tempfile
import unittest
from pathlib import Path

from log_parser import (CSV_FIELDS, parse_log_directory, parse_single_log,
                        result_to_csv_row)
from result_compare import MATCH_EXACT, match_case_rows

TS = "2026-12-21 10:00:00,000"


def _metrics_dict(warmup, measured_input, measured_output):
    """容器内 save_file.get_data 输出的指标字典 (input_len/output_len 为统计值)。"""
    return {
        "current_time": "2026-12-21 10:20:00",
        "input_len": measured_input,
        "output_len": 1.0 if warmup else measured_output,
        "total_req": 27.0,
        "max_cc": "12",
        "cc": 12.0,
        "rr": 0,
        "TTFT avg": 20.1 if warmup else 4523.1,
        "TTFT P90": 25.5 if warmup else 4900.3,
        "TPOT avg": 12.3,
        "TPOT SLO_P90": 15.4,
        "E2E_time": 35.2,
        "output_throughput": 312.5,
        "single_output_throughput": 312.5,
        "E2E_throughput": 50000.0,
        "single_E2E_throughput": 50000.0,
        "qps": 8.5,
        "qpm": 510.0,
        "input_token_throughput": 48000.0,
        "prefill_token_throughput": 47000.0,
        "E2EL avg": 6123.4,
        "E2EL P90": 6800.1,
    }


def build_log(input_len=65536, output_len=512, measured_input=65540.2,
              measured_output=511.3, include_config=True):
    """构造一份 aisbench_test.py 的测试日志 (前缀预热 + 全量数据集两阶段)。"""
    lines = [f"{TS} - INFO - aisbench.log has been cleared for this run."]
    if include_config:
        lines += [
            f"{TS} - INFO - input token length: {input_len}",
            f"{TS} - INFO - output token length: {output_len}",
            f"{TS} - INFO - number of dataset: 27",
            f"{TS} - INFO - concurrency: 12",
        ]
    lines += [
        f"{TS} - INFO - [开始] 前缀数据集测试",
        # 预热阶段 output_len = 1, 解析时应跳过
        f"{TS} - INFO - {_metrics_dict(True, measured_input, measured_output)}",
        f"{TS} - INFO - [完成] 前缀数据集测试完成，结果保存在aisbench_result.csv",
        "=" * 20,
        "Prefix cache hit summary",
        "ALL_PODS   0.0%   0/0   0.0%   0/0",
        "=" * 20,
        f"{TS} - INFO - [开始] 全量数据集测试",
        "Performance Results of task vllm-api-stream-chat_gsm8k_gen_0_shot_cot_str_perf",
        "+--------+--------+-----------+-----------+-----------+",
        "| Items  | Total  | Average   | Median    | P90       |",
        "+--------+--------+-----------+-----------+-----------+",
        "| TTFT   | total  | 4523.1 ms | 4400.2 ms | 4900.3 ms |",
        "| TPOT   | total  | 12.3 ms   | 11.8 ms   | 15.4 ms   |",
        "| E2EL   | total  | 6123.4 ms | 5900.1 ms | 6800.1 ms |",
        "Common Metrics:",
        "Concurrency              12.0",
        "Benchmark Duration(s)    35.2",
        "Total Requests           27",
        f"InputTokens              {measured_input}",
        f"OutputTokens             {measured_output}",
        "Total Token Throughput   50000.0 token/s",
        "Input Token Throughput   48000.0 token/s",
        "Output Token Throughput  312.5 token/s",
        "Prefill Token Throughput 47000.0 token/s",
        "Request Throughput       8.5 req/s",
        f"{TS} - INFO - {_metrics_dict(False, measured_input, measured_output)}",
        f"{TS} - INFO - [完成] 全量数据集测试完成，结果保存在aisbench_result.csv",
        "=" * 20,
        "Prefix cache hit summary",
        "ALL_PODS   92.3%   1200/1300   91.8%   1100/1200",
        "=" * 20,
    ]
    return "\n".join(lines) + "\n"


class ParseSingleLogTests(unittest.TestCase):
    def _write(self, folder, name, content):
        path = Path(folder) / name
        path.write_text(content, encoding="utf-8")
        return str(path)

    def test_configured_lengths_override_measured_values(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, "test_1_65536_512.log", build_log())
            result = parse_single_log(path)

        self.assertIsNotNone(result)
        # 用例标识取日志开头的配置值, 而不是 AISBench 统计的平均长度
        self.assertEqual(result["input_len"], 65536.0)
        self.assertEqual(result["output_len"], 512.0)
        # 其余指标仍来自 AISBench 统计与性能表格
        row = result_to_csv_row(result)
        self.assertEqual(row["TTFT_avg"], 4523.1)
        self.assertEqual(row["TTFT_P90"], 4900.3)
        self.assertEqual(row["TPOT_SLO_P90"], 15.4)
        self.assertEqual(row["cc"], 12.0)
        self.assertEqual(row["output_throughput"], 312.5)
        self.assertEqual(row["hbm_hit_rate"], 92.3)
        self.assertEqual(row["external_hit_rate"], 91.8)

    def test_measured_values_are_skipped_when_output_len_is_one(self):
        """预热阶段(output_len=1)的统计结果不应覆盖全量测试的结果。"""
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, "test_1.log", build_log())
            result = parse_single_log(path)
        self.assertEqual(result["TTFT avg"], 4523.1)
        self.assertEqual(result["total_req"], 27.0)

    def test_falls_back_to_measured_values_without_config_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._write(tmp, "test_1.log",
                               build_log(include_config=False))
            result = parse_single_log(path)
        self.assertEqual(result["input_len"], 65540.2)
        self.assertEqual(result["output_len"], 511.3)

    def test_missing_log_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            empty = self._write(tmp, "test_1.log", "no metrics here\n")
            self.assertIsNone(parse_single_log(empty))


class ParseLogDirectoryTests(unittest.TestCase):
    def test_csv_rows_use_configured_lengths_and_match_exactly(self):
        """相同配置的两次运行统计长度不同, 生成的 CSV 仍应能按长度精确匹配。"""
        with tempfile.TemporaryDirectory() as tmp:
            log_dir = Path(tmp) / "test_logs"
            log_dir.mkdir()
            (log_dir / "test_1_65536_512.log").write_text(
                build_log(measured_input=65540.2, measured_output=511.3),
                encoding="utf-8")
            (log_dir / "preflight.log").write_text("预检查通过\n",
                                                   encoding="utf-8")
            csv_a = Path(tmp) / "results_a.csv"
            rows_a = parse_log_directory(str(log_dir), str(csv_a))

            (log_dir / "test_1_65536_512.log").write_text(
                build_log(measured_input=65538.9, measured_output=512.6),
                encoding="utf-8")
            csv_b = Path(tmp) / "results_b.csv"
            rows_b = parse_log_directory(str(log_dir), str(csv_b))

            with open(csv_b, newline="", encoding="utf-8") as handle:
                header = next(csv.reader(handle))

        self.assertEqual(header, CSV_FIELDS)
        self.assertEqual([row["input_len"] for row in rows_a], [65536.0])
        self.assertEqual([row["input_len"] for row in rows_b], [65536.0])
        self.assertEqual([row["output_len"] for row in rows_b], [512.0])

        matches, unmatched_a, unmatched_b = match_case_rows(rows_a, rows_b)
        self.assertEqual([match["kind"] for match in matches], [MATCH_EXACT])
        self.assertEqual((unmatched_a, unmatched_b), (0, 0))


if __name__ == "__main__":
    unittest.main()
