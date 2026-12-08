from __future__ import annotations

import unittest

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from cumcm_lab.figures.qa import inspect_figure_object
from cumcm_lab.figures.style import PROFILES, publication_style


class FigureAxisTextQATests(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = PROFILES["single_column"]
        self.style = publication_style(self.profile)
        self.style.__enter__()
        self.addCleanup(self.style.__exit__, None, None, None)
        self.figure, self.axis = plt.subplots(figsize=self.profile.figsize)
        self.addCleanup(plt.close, self.figure)
        self.figure.subplots_adjust(left=0.24, right=0.90, bottom=0.28, top=0.88)
        self.axis.plot([0, 1, 2], [1, 2, 3])
        self.axis.set_xlabel("Time / s")
        self.axis.set_ylabel("Error / m")
        self.axis.set_xticks([0, 1, 2], ["zero", "one", "two"])
        self.axis.set_yticks([1, 2, 3])

    def assert_rejected(self, code: str, text: str) -> None:
        report = inspect_figure_object(self.figure, self.profile)
        self.assertFalse(report.passed, report.to_dict())
        self.assertTrue(
            any(item.code == code and text in item.message for item in report.findings),
            report.to_dict(),
        )

    def test_readable_axis_text_passes(self) -> None:
        report = inspect_figure_object(self.figure, self.profile)
        self.assertTrue(report.passed, report.to_dict())

    def test_small_axis_label_is_rejected(self) -> None:
        self.axis.xaxis.label.set_fontsize(4)
        self.assert_rejected("TEXT_TOO_SMALL", "Time / s")

    def test_small_major_tick_is_rejected(self) -> None:
        self.axis.get_xticklabels()[1].set_fontsize(4)
        self.assert_rejected("TEXT_TOO_SMALL", "one")

    def test_small_minor_tick_is_rejected(self) -> None:
        self.axis.set_xticks([0.5], ["half"], minor=True)
        self.axis.tick_params(axis="x", which="minor", labelsize=4)
        self.assert_rejected("TEXT_TOO_SMALL", "half")

    def test_clipped_axis_label_is_rejected(self) -> None:
        self.axis.set_xlabel("Time / s", labelpad=150)
        self.assert_rejected("TEXT_OUTSIDE_CANVAS", "Time / s")

    def test_small_scientific_notation_multiplier_is_rejected(self) -> None:
        self.axis.set_yticks([1e6, 2e6, 3e6])
        self.axis.ticklabel_format(axis="y", style="sci", scilimits=(0, 0))
        self.axis.yaxis.get_offset_text().set_fontsize(4)
        self.figure.canvas.draw()
        multiplier = self.axis.yaxis.get_offset_text().get_text()
        self.assertTrue(multiplier)
        self.assert_rejected("TEXT_TOO_SMALL", multiplier)

    def test_small_colorbar_label_is_rejected(self) -> None:
        image = self.axis.imshow([[0, 1], [2, 3]])
        colorbar = self.figure.colorbar(image, ax=self.axis)
        colorbar.set_label("Scale", fontsize=4)
        self.assert_rejected("TEXT_TOO_SMALL", "Scale")

    def test_axis_off_does_not_report_undrawn_labels(self) -> None:
        self.axis.set_xlabel("Hidden", fontsize=4, labelpad=100)
        self.axis.tick_params(labelsize=4)
        self.axis.set_axis_off()
        report = inspect_figure_object(self.figure, self.profile)
        self.assertTrue(report.passed, report.to_dict())

    def test_hidden_coordinate_axis_does_not_report_undrawn_labels(self) -> None:
        self.axis.set_xlabel("Hidden", fontsize=4, labelpad=100)
        self.axis.xaxis.set_visible(False)
        report = inspect_figure_object(self.figure, self.profile)
        self.assertTrue(report.passed, report.to_dict())


if __name__ == "__main__":
    unittest.main()
