# -*- coding: utf-8 -*-
"""结果对比功能测试: 自定义标注 + 单文件HTML报告导出"""
import csv
import os
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from unittest import mock

import base64
import re

import result_compare
import i18n
from result_compare import (MATCH_EXACT, MATCH_INPUT, MATCH_INPUT_TOLERANCE,
                            MATCH_TOLERANCE, ResultCompareDialog,
                            lengths_within_tolerance, match_case_rows,
                            render_chart_png, sanitize_name,
                            load_result_csv)
from log_parser import CSV_FIELDS


def _write_csv(path: Path, values):
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for base in values:
            row = {field: "" for field in CSV_FIELDS}
            row.update({
                "input_len": base[0], "output_len": base[1],
                "total_req": 10000, "max_cc": 100, "cc": 80,
                "TTFT_avg": base[2], "TPOT_avg": base[3],
                "output_throughput": base[4], "qps": base[5],
                "hbm_hit_rate": base[6], "external_hit_rate": base[7],
            })
            writer.writerow(row)


def _sample_rows():
    return [
        (4096, 1024, "120.5", "15.2", "850.4", "12.3", "92.1", "5.4"),
        (16384, 2048, "210.8", "18.9", "640.2", "9.8", "88.7", "8.1"),
    ]


class SanitizeNameTests(unittest.TestCase):
    def test_replaces_unsafe_characters(self):
        self.assertEqual(sanitize_name("result_test_甲/乙:2*3"), "result_test_甲_乙_2_3")
        self.assertEqual(sanitize_name("   "), "run")
        self.assertEqual(sanitize_name(""), "run")
        self.assertEqual(sanitize_name("x" * 100, max_len=10), "xxxxxxxxxx")


class ResultCompareDialogTests(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)

        self.csv_a = self.dir / "result_test_baseline_20261031.csv"
        self.csv_b = self.dir / "result_test_optimized_20261031.csv"
        _write_csv(self.csv_a, _sample_rows())
        _write_csv(self.csv_b, [
            (4096, 1024, "98.4", "13.1", "920.7", "14.1", "95.3", "3.2"),
            (16384, 2048, "180.2", "16.4", "705.9", "11.2", "91.8", "6.5"),
        ])

        self.dialog = ResultCompareDialog(self.root)
        # 自绘确认框会等待用户点击, 无头测试中必须替换为普通Mock。
        showinfo_patch = mock.patch("result_compare.showinfo")
        showinfo_patch.start()
        self.addCleanup(showinfo_patch.stop)
        self.addCleanup(self._close)

    def _close(self):
        try:
            self.dialog.dialog.destroy()
        finally:
            self.root.destroy()

    def test_browse_csv_auto_fills_label_from_filename(self):
        self.dialog.label_a_var.set("")
        with mock.patch("result_compare.filedialog.askopenfilename",
                        return_value=str(self.csv_a)):
            self.dialog._browse_csv(self.dialog.file_a_var)
        self.assertEqual(self.dialog.file_a_var.get(), str(self.csv_a))
        self.assertEqual(self.dialog.label_a_var.get(),
                         "result_test_baseline_20261031")

    def test_auto_fill_does_not_override_user_label(self):
        self.dialog.label_a_var.set("我的基线")
        with mock.patch("result_compare.filedialog.askopenfilename",
                        return_value=str(self.csv_a)):
            self.dialog._browse_csv(self.dialog.file_a_var)
        self.assertEqual(self.dialog.label_a_var.get(), "我的基线")
        self.assertEqual(self.dialog._label_a(), "我的基线")

    def test_label_falls_back_to_filename_then_ab(self):
        self.dialog.file_a_var.set(str(self.csv_a))
        self.dialog.label_a_var.set("")
        self.assertEqual(self.dialog._label_a(), "result_test_baseline_20261031")
        self.dialog.file_a_var.set("")
        self.assertEqual(self.dialog._label_a(), "A")

    def _load_and_compare(self, label_a="基线v1", label_b="优化后v2"):
        self.dialog.file_a_var.set(str(self.csv_a))
        self.dialog.file_b_var.set(str(self.csv_b))
        self.dialog.label_a_var.set(label_a)
        self.dialog.label_b_var.set(label_b)
        self.dialog._load_data()
        self.dialog._do_compare()
        self.assertTrue(self.dialog.compared)
        self.assertEqual(len(self.dialog.selected_matches), 2)

    def test_compare_uses_custom_labels_in_chart_legend(self):
        self._load_and_compare()
        charts = [c for c in self.dialog.charts_inner.winfo_children()
                  if isinstance(c, result_compare.BarChartWidget)]
        self.assertTrue(charts)
        for chart in charts:
            self.assertEqual(chart.name_a, "A: 基线v1")
            self.assertEqual(chart.name_b, "B: 优化后v2")

    def test_export_report_writes_single_html_with_table_and_charts(self):
        if not result_compare.PIL_AVAILABLE:
            self.skipTest("Pillow not installed")
        self._load_and_compare()
        report = self.dir / "compare_report_基线v1_vs_优化后v2.html"
        with mock.patch("result_compare.filedialog.asksaveasfilename",
                        return_value=str(report)) as ask_save:
            self.dialog._export_report()

        ask_save.assert_called_once()
        self.assertTrue(report.is_file())
        # 不再分散导出多张PNG, 全部内容汇总在单个HTML文件中
        self.assertEqual(list(self.dir.glob("*.png")), [])

        text = report.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("<!DOCTYPE html>"))
        self.assertIn("AISBench 结果对比分析报告", text)
        self.assertIn("差异对比表 (Δ = B - A)", text)
        self.assertIn("柱状对比图", text)
        self.assertIn("基线v1", text)
        self.assertIn("优化后v2", text)
        self.assertIn("TTFT平均 A", text)
        embedded = text.count("data:image/png;base64,")
        self.assertEqual(embedded, len(self.dialog.selected_metrics))

        first_image = re.search(r"data:image/png;base64,([A-Za-z0-9+/=]+)",
                                text).group(1)
        self.assertTrue(base64.b64decode(first_image).startswith(
            b"\x89PNG\r\n\x1a\n"))

    def test_export_report_requires_comparison_first(self):
        with mock.patch("result_compare.showwarning") as warn:
            self.dialog._export_report()
        warn.assert_called_once()

    def test_export_report_status_is_english(self):
        if not result_compare.PIL_AVAILABLE:
            self.skipTest("Pillow not installed")
        i18n.set_language("en")
        try:
            self._load_and_compare()
            report = self.dir / "report-en.html"
            with mock.patch("result_compare.filedialog.asksaveasfilename",
                            return_value=str(report)):
                self.dialog._export_report()
            status = self.dialog.compare_status_lbl.cget("text")
            self.assertTrue(status.startswith("Exported report: "))
            text = report.read_text(encoding="utf-8")
            self.assertIn("AISBench result comparison report", text)
            self.assertIn("Difference table (Δ = B - A)", text)
            self.assertIn("Bar charts", text)
        finally:
            i18n.set_language("zh")

    def test_difference_table_is_resizable_fullscreen_and_draggable(self):
        i18n.set_language("en")
        try:
            # 结果对比窗口在打开时固定语言；按英文语言重新创建后再验收
            self.dialog.dialog.destroy()
            self.dialog = ResultCompareDialog(self.root)
            self._load_and_compare()
            self.assertTrue(all(self.dialog.dialog.resizable()))
            self.assertEqual(self.dialog.fullscreen_btn.cget("text"), "Full screen")

            tree = self.dialog.compare_tree
            with mock.patch.object(tree, "xview_scroll") as xview_scroll, \
                    mock.patch.object(tree, "yview_scroll") as yview_scroll:
                tree.event_generate("<ButtonPress-1>", x=10, y=10)
                tree.event_generate("<B1-Motion>", x=34, y=42)
                self.assertTrue(xview_scroll.called)
                self.assertTrue(yview_scroll.called)
            self.assertTrue(tree.bind("<ButtonPress-2>"))
            self.assertTrue(tree.bind("<B2-Motion>"))

            scrollbars = [
                widget for widget in tree.master.winfo_children()
                if isinstance(widget, tk.Scrollbar)
            ]
            orientations = {str(widget.cget("orient")) for widget in scrollbars}
            self.assertIn("vertical", orientations)
            self.assertIn("horizontal", orientations)
        finally:
            i18n.set_language("zh")

    def test_export_csv_default_name_contains_labels(self):
        self._load_and_compare()
        captured = {}

        def fake_save(parent=None, title=None, defaultextension=None,
                      initialfile=None, filetypes=None):
            captured["name"] = initialfile
            return str(self.dir / captured["name"])

        with mock.patch("result_compare.filedialog.asksaveasfilename",
                        side_effect=fake_save):
            self.dialog._export_csv()
        self.assertIn("基线v1", captured["name"])
        self.assertIn("优化后v2", captured["name"])
        self.assertTrue((self.dir / captured["name"]).exists())

    def test_tolerance_match_is_labelled_in_ui_and_table(self):
        # 旧版 CSV 记录 AISBench 统计长度(存在浮动), 新版 CSV 记录配置长度
        old_csv = self.dir / "results_old.csv"
        new_csv = self.dir / "results_new.csv"
        _write_csv(old_csv, [
            (65540, 511, "4523.1", "12.3", "312.5", "8.5", "92.3", "91.8")])
        _write_csv(new_csv, [
            (65536, 512, "3612.4", "11.8", "389.7", "10.4", "95.8", "95.2")])

        previous_language = i18n.get_language()
        i18n.set_language("zh")
        try:
            self.dialog.file_a_var.set(str(old_csv))
            self.dialog.file_b_var.set(str(new_csv))
            self.dialog._load_data()
            self.dialog._do_compare()
        finally:
            i18n.set_language(previous_language)

        self.assertIn("容差 1", self.dialog.load_status_lbl.cget("text"))

        labels = [child.cget("text")
                  for child in self.dialog.cases_inner.winfo_children()]
        self.assertEqual(len(labels), 1)
        self.assertIn("输入 A:65540 B:64K", labels[0])
        self.assertIn("输出 A:511 B:512", labels[0])
        self.assertIn("[容差]", labels[0])

        tree = self.dialog.compare_tree
        row = tree.item(tree.get_children()[0])["values"]
        self.assertEqual(list(row[:3]), ["容差", "65540/64K", "511/512"])


def _length_row(input_len, output_len, req=100, max_cc=10):
    return {"input_len": input_len, "output_len": output_len,
            "total_req": req, "max_cc": max_cc}


class MatchCaseRowsToleranceTests(unittest.TestCase):
    """长度容差匹配: 兼容 AISBench 统计长度在多次运行之间的浮动"""

    def test_fluctuating_lengths_match_within_tolerance(self):
        matches, unmatched_a, unmatched_b = match_case_rows(
            [_length_row(65540, 511), _length_row(32771, 1023)],
            [_length_row(65536, 512), _length_row(32768, 1024)])
        self.assertEqual([match["kind"] for match in matches],
                         [MATCH_TOLERANCE, MATCH_TOLERANCE])
        self.assertEqual((unmatched_a, unmatched_b), (0, 0))
        # 结果按 A 侧输入长度排序
        self.assertEqual(matches[0]["row_a"]["input_len"], 32771)

    def test_exact_match_wins_over_tolerance(self):
        rows_a = [_length_row(65536, 512), _length_row(65540, 512)]
        matches, unmatched_a, unmatched_b = match_case_rows(
            rows_a, [_length_row(65536, 512)])
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]["kind"], MATCH_EXACT)
        self.assertIs(matches[0]["row_a"], rows_a[0])
        self.assertEqual((unmatched_a, unmatched_b), (1, 0))

    def test_closest_candidate_is_paired_first(self):
        rows_a = [_length_row(65000, 512), _length_row(65536, 512)]
        matches, unmatched_a, _ = match_case_rows(
            rows_a, [_length_row(65539, 512)])
        self.assertEqual(len(matches), 1)
        self.assertIs(matches[0]["row_a"], rows_a[1])
        self.assertEqual(matches[0]["kind"], MATCH_TOLERANCE)
        self.assertEqual(unmatched_a, 1)

    def test_different_sizes_are_never_merged(self):
        matches, unmatched_a, unmatched_b = match_case_rows(
            [_length_row(16384, 512), _length_row(65536, 512)],
            [_length_row(32768, 512)])
        self.assertEqual(matches, [])
        self.assertEqual((unmatched_a, unmatched_b), (2, 1))

    def test_output_mismatch_falls_back_to_input_tolerance(self):
        matches, _, _ = match_case_rows(
            [_length_row(65536, 512)], [_length_row(65540, 300)])
        self.assertEqual([match["kind"] for match in matches],
                         [MATCH_INPUT_TOLERANCE])

    def test_input_only_exact_match_is_kept(self):
        matches, _, _ = match_case_rows(
            [_length_row(65536, 512)], [_length_row(65536, 1024)])
        self.assertEqual([match["kind"] for match in matches], [MATCH_INPUT])

    def test_pair_match_precedes_input_only_match(self):
        """输入+输出都接近的候选, 应优先于仅输入长度相同的候选。"""
        rows_b = [_length_row(65536, 1024), _length_row(65540, 511)]
        matches, _, unmatched_b = match_case_rows(
            [_length_row(65536, 512)], rows_b)
        self.assertEqual(len(matches), 1)
        self.assertIs(matches[0]["row_b"], rows_b[1])
        self.assertEqual(matches[0]["kind"], MATCH_TOLERANCE)
        self.assertEqual(unmatched_b, 1)

    def test_length_tolerance_boundaries(self):
        # 相对容差 1% (65536 + 661 仍在一倍上限内, 662 超出)
        self.assertTrue(lengths_within_tolerance(65536, 65536 + 661))
        self.assertFalse(lengths_within_tolerance(65536, 65536 + 662))
        # 小长度使用绝对下限 32 tokens
        self.assertTrue(lengths_within_tolerance(100, 132))
        self.assertFalse(lengths_within_tolerance(100, 133))
        self.assertFalse(lengths_within_tolerance(None, 100))

    def test_chart_label_marks_different_lengths(self):
        label = ResultCompareDialog._chart_label({
            "row_a": _length_row(65536, 512),
            "row_b": _length_row(65540, 511)})
        self.assertTrue(label.startswith("64K↔65540 512↔511\n"), label)


class RenderChartPngTests(unittest.TestCase):
    def test_renders_file_without_dialog(self):
        if not result_compare.PIL_AVAILABLE:
            self.skipTest("Pillow not installed")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "chart.png")
            result = render_chart_png(
                path, title="TTFT平均", labels=["4K/1K\nr10k c100", "16K/2K\nr10k c100"],
                values_a=[120.5, 210.8], values_b=[98.4, 180.2],
                name_a="A: 基线v1", name_b="B: 优化后v2",
                unit="ms", decimals=2)
            self.assertEqual(result, path)
            self.assertTrue(os.path.isfile(path))
            from PIL import Image
            with Image.open(path) as image:
                self.assertEqual(image.size, (1280, 640))

    def test_handles_missing_values(self):
        if not result_compare.PIL_AVAILABLE:
            self.skipTest("Pillow not installed")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "chart.png")
            render_chart_png(path, title="QPS", labels=["a", "b"],
                             values_a=[None, 5.0], values_b=[3.0, None],
                             name_a="A", name_b="B")
            self.assertTrue(os.path.isfile(path))

    def test_empty_data_renders_placeholder(self):
        if not result_compare.PIL_AVAILABLE:
            self.skipTest("Pillow not installed")
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "chart.png")
            render_chart_png(path, title="QPS", labels=["a"],
                             values_a=[None], values_b=[None],
                             name_a="A", name_b="B")
            self.assertTrue(os.path.isfile(path))


if __name__ == "__main__":
    unittest.main()
