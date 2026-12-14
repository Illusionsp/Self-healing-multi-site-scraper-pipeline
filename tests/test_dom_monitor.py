from __future__ import annotations

import unittest

from core.dom_monitor import compute_structural_fingerprint


class TestDOMMonitor(unittest.TestCase):
    def test_dom_fingerprint_stable_for_same_structure(self):
        html1 = "<html><body><div class='a'><h1>Title</h1><span class='price'>$1</span></div></body></html>"
        html2 = "<html><body><div class='a'><h1>Other</h1><span class='price'>$999</span></div></body></html>"
        self.assertEqual(
            compute_structural_fingerprint(html1).fingerprint,
            compute_structural_fingerprint(html2).fingerprint,
        )

    def test_dom_fingerprint_changes_on_structure_change(self):
        html1 = "<html><body><div class='a'><h1>Title</h1></div></body></html>"
        html2 = "<html><body><section class='b'><h2>Title</h2></section></body></html>"
        self.assertNotEqual(
            compute_structural_fingerprint(html1).fingerprint,
            compute_structural_fingerprint(html2).fingerprint,
        )


if __name__ == "__main__":
    unittest.main()
