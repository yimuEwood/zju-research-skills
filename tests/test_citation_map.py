"""Citations stay attached to each occurrence, not merely their printed number."""
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from tests.specialization_support import ROOT, cli, read_json, script, write_json

M = script("reference-audit","map_citations")
EXAMPLE = ROOT/"examples"/"引用核对"


class CitationMap(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.bib = EXAMPLE/"文献库.bib"

    def file(self,text,name="稿件.md"):
        path = self.root/name
        path.write_text(text,encoding="utf-8")
        return path

    def test_injected_issues_not_array_false_positive(self):
        data = M.audit(EXAMPLE/"练习稿.md",[self.bib])
        self.assertEqual(data["flag_counts"],dict(missing_entry=1,not_cited=1,year_for_review=1,
                            duplicate_identifier=1,ambiguous_bracket=1))
        self.assertEqual(data["counts"]["distinct_numbers"],3)
        self.assertEqual(data["numbered_bibliography"][0]["library_matches"],["1:文献库.bib#1"])
        self.assertEqual(data["in_text"][1]["labels"],[2,3])
        self.assertNotIn("24", str(data["in_text"]))

    def test_chinese_punctuation_bracket_and_dotted_number_formats(self):
        path = self.file("背景【１，２–４；５】和[6]。\n参考文献：\n[1] 甲\n（2）乙\n3. 丙\n4) 丁\n5、戊\n6.己")
        data = M.audit(path)
        self.assertFalse(data["flags"],data)
        self.assertEqual([r["number"] for r in data["numbered_bibliography"]],[1,2,3,4,5,6])

    def test_appendix_continues_citations_and_not_the_previous_entry(self):
        data = M.audit(self.file("方法见 [1]\n## References\n[1] A\n second line\n[2] B\n## 附录一\n数据见 [2]"))
        self.assertFalse(data["flags"])
        self.assertEqual(data["numbered_bibliography"][0]["end"],"line[4]")
        self.assertEqual(data["numbered_bibliography"][1]["cited_at"],["line[7]"])

    def test_docx_final_view_includes_visible_fields_and_table_not_deleted_marks(self):
        path = self.root/"投稿稿.docx"
        with zipfile.ZipFile(path,"w") as doc:
            doc.writestr("word/document.xml", """<w:document xmlns:w="urn:w"><w:body>
            <w:p><w:del><w:r><w:delText>[44]</w:delText></w:r></w:del>
            <w:r><w:instrText>DO NOT READ [77]</w:instrText></w:r>
            <w:r><w:t>See [</w:t></w:r><w:r><w:t>1]</w:t></w:r></w:p>
            <w:tbl><w:tr><w:tc><w:p><w:r><w:t>See [2]</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
            <w:p><w:r><w:t>References</w:t></w:r></w:p><w:p><w:r><w:t>1. A title</w:t></w:r></w:p>
            </w:body></w:document>""")
        data = M.audit(path)
        self.assertEqual(data["counts"]["distinct_numbers"],2)
        self.assertEqual(data["flags"][0]["location"],"table[1].row[1].cell[1].paragraph[1]")
        self.assertIn("域",M.report(data))

    def test_bibliography_not_found_does_not_claim_no_errors(self):
        without_list = M.audit(self.file("Text [1–7]."))
        self.assertEqual(without_list["flag_counts"],{"no_numbered_list":1})
        unsupported = M.audit(self.file("Author and coauthors (2023) reported a result."))
        self.assertTrue(unsupported["review_required"])
        self.assertIn("no_supported_citations",unsupported["flag_counts"])

    def test_ambiguous_numbers_ignored_code_and_link_targets(self):
        body = "99% CI [0,15], 方程 [2]，数组[4]。[1](target)\n~~~py\nx = [8]\n~~~\n结果 [6]\nReferences\n[6] Main"
        data = M.audit(self.file(body))
        self.assertEqual(data["flag_counts"],{"ambiguous_bracket":3})
        self.assertEqual(data["counts"]["distinct_numbers"],1)

    def test_range_must_be_ascending_and_bounded(self):
        for value in ["7–2","0","1-201","1–9999999","1,,2","2;3-"]:
            with self.assertRaises(ValueError):
                M.expand(value)
        self.assertEqual(len(M.expand("1–200")),200)
        data = M.audit(self.file("A [1, 1, 3-2] or [3,3]\nReferences\n[3] C"))
        self.assertEqual(data["flag_counts"],{"range_out_of_bounds":1,"repeated_in_cluster":1})

    def test_same_key_in_two_libraries_is_ambiguous_not_an_arbitrary_match(self):
        data = M.audit(self.file("试读 [@Harris2020; @Rougier2014]。"),[self.bib,self.bib])
        self.assertEqual(data["flag_counts"],{"duplicate_key":2})
        self.assertEqual(len(data["key_map"][1]["matches"]),2)

    def test_cite_keys_are_case_sensitive_and_tex_comments_skipped(self):
        src = self.file(r"""\citep[see][3]{Harris2020,Rougier2014}. % \cite{fake}
        price 20\% reported by \textcite{rougier2014}
        ""","thesis.tex")
        data = M.audit(src,[self.bib])
        self.assertEqual(data["flag_counts"],{"missing_key":1})
        self.assertEqual(data["flags"][0]["detail"],"rougier2014")
        self.assertEqual(data["counts"]["clusters"],2)

    def test_pandoc_locator_and_nocite(self):
        data = M.audit(self.file("参见 [@Harris2020, p. 33; -@Rougier2014] 和 [@notinbib]"),[self.bib])
        self.assertEqual(data["flags"][0]["detail"],"notinbib")
        self.assertEqual(data["counts"]["distinct_keys"],3)
        self.assertEqual(M.audit(self.file("见 [@Harris2020]"))["flag_counts"],{"no_library":1})

    def test_citation_order_optional_and_positions_for_missing_number(self):
        path = self.file("见 [2,3]。\n参见 [1, 3]。\n参考文献\n[1] 文章\n[2] 语言")
        data = M.audit(path)
        self.assertEqual(data["flag_counts"],{"missing_entry":1})
        self.assertEqual(data["flags"][0]["all_locations"],["line[1]","line[2]"])
        self.assertIn("order_for_review",M.audit(path,sequential=True)["flag_counts"])

    def test_different_doi_pmid_on_one_line(self):
        path = self.file("资料 [1]。\n参考文献\n[1] Title. DOI:10.4567/x(A). PMID: 123456.")
        source = write_json(self.root/"library.json",[{"doi":"10.4567/x(A)","pmid":"9911223"}])
        data = M.audit(path,[source])
        self.assertEqual(data["flag_counts"],{"not_in_library":1,"conflicting_identifier":1})
        self.assertEqual(data["numbered_bibliography"][0]["identifiers"],["doi:10.4567/x(a)","pmid:123456"])

    def test_ris_with_same_doi_different_title_year(self):
        source = self.file("TY  - JOUR\nTI  - A study of a second result\nDO  - 10.5555/abc\nPY  - 2019\nER  -\n","ref.ris")
        path = self.file("见 [1]\nReferences\n[1] Another title. 2020; DOI:10.5555/abc.")
        data = M.audit(path,[source])
        self.assertEqual(data["flag_counts"],{"year_for_review":1,"title_for_review":1})

    def test_duplicate_labels_and_shared_identifiers(self):
        data = M.audit(self.file("文章 [1]\n参考文献\n[1] Alpha doi:10.4321/X.\n[1] Beta DOI:10.4321/x"))
        self.assertEqual(data["flag_counts"],{"duplicate_number":1,"duplicate_identifier":1})

    def test_cli_and_separate_outputs(self):
        src = self.file("[@missing]")
        dest = self.root/"out.json"
        result = cli(M,self.root,src,"--library",self.bib,"--output",dest,"--strict",code=1)
        self.assertEqual(json.loads(result)["flags"],1)
        self.assertTrue(read_json(dest)["review_required"])
        cli(M,self.root,src,"--output",src,code=2)
        self.assertEqual(src.read_text(encoding="utf-8"),"[@missing]")

    def list_doc(self, depth=0, start=1, manual="", numfmt="decimal", inherit=False):
        path = self.root/"自动列表.docx"
        num = f'<w:numPr><w:ilvl w:val="{depth}"/><w:numId w:val="7"/></w:numPr>'
        with zipfile.ZipFile(path,"w") as doc:
            doc.writestr("word/styles.xml",f"""<w:styles xmlns:w="urn:w">
            <w:style w:styleId="child"><w:basedOn w:val="base"/></w:style>
            <w:style w:styleId="base"><w:pPr>{num}</w:pPr></w:style></w:styles>""")
            doc.writestr("word/numbering.xml",f"""<w:numbering xmlns:w="urn:w">
            <w:abstractNum w:abstractNumId="99"><w:lvl w:ilvl="0"><w:numFmt w:val="{numfmt}"/>
            <w:start w:val="1"/><w:lvlText w:val="[%1]"/></w:lvl></w:abstractNum>
            <w:num w:numId="7"><w:abstractNumId w:val="99"/>
            <w:lvlOverride w:ilvl="0"><w:startOverride w:val="{start}"/></w:lvlOverride>
            </w:num></w:numbering>""")
            p = '<w:pStyle w:val="child"/>' if inherit else num
            doc.writestr("word/document.xml",f"""<w:document xmlns:w="urn:w"><w:body>
            <w:p><w:r><w:t>比对 [{start}–{start+1}]</w:t></w:r></w:p>
            <w:p><w:r><w:t>参考文献</w:t></w:r></w:p>
            <w:p><w:pPr>{p}</w:pPr><w:r><w:t>{manual}Alpha</w:t></w:r></w:p>
            <w:p><w:pPr>{p}</w:pPr><w:r><w:t>Beta</w:t></w:r></w:p>
            </w:body></w:document>""")
        return path

    def test_decimal_list_and_override(self):
        data = M.audit(self.list_doc(start=5))
        self.assertEqual(data["flags"],[])
        self.assertEqual([r["number"] for r in data["numbered_bibliography"]],[5,6])

    def test_automatic_numbering_from_parent_style(self):
        data = M.audit(self.list_doc(inherit=True))
        self.assertEqual([r["number"] for r in data["numbered_bibliography"]],[1,2])
        self.assertIn("推算", M.report(data))
        self.assertTrue(all(r["number_source"]=="word_list" for r in data["numbered_bibliography"]))

    def test_nondecimal_or_multilevel_not_numbered_by_assumption(self):
        self.assertIn("unsupported_numbering",M.audit(self.list_doc(depth=1))["flag_counts"])
        self.assertIn("unsupported_numbering",M.audit(self.list_doc(numfmt="bullet"))["flag_counts"])
        self.assertIn("mixed_labels",M.audit(self.list_doc(manual="[1] "))["flag_counts"])
