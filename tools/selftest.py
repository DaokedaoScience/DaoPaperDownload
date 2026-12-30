# -*- coding: utf-8 -*-
# Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
# SPDX-License-Identifier: Apache-2.0
"""自检：不联网，用编造的小例子把关键规则跑一遍。发布前必须全过。"""
import os, sys, tempfile
sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import PIRATE, VERSION, doi_of, flat, safe_name, setup_console

BAD = []


def ok(name, cond):
    if not cond:
        BAD.append(name)
        print("  ✗ " + name)


def pdf(path, pages):
    import pymupdf
    d = pymupdf.open()
    for t in pages:
        d.new_page().insert_textbox(pymupdf.Rect(50, 50, 550, 800), t, fontsize=10)
    d.save(path)
    d.close()


def names():
    from who import Name
    n = Name("张小明", ["Xiaoming Zhang"])
    for raw, want in (("Xiaoming Zhang", 2), ("Xiao-Ming Zhang", 2), ("Zhang, Xiaoming", 2), ("Zhang Xiao Ming", 2), ("X. Zhang", 1), ("X.-M. Zhang", 1), ("Zhang X", 1), ("张小明", 2),
                      ("Xiaoli Zhang", 0), ("Xiaoming Wang", 0), ("Li Zhang", 0), ("Y. Zhang", 0)):
        ok(f"署名 {raw} 应为 {want}，得到 {n.match(raw)}", n.match(raw) == want)
    w = Name("", ["Wei Zhang"])
    ok("Wei Yan Zhang 不是 Wei Zhang", w.match("Wei Yan Zhang") == 0)
    ok("John A. Smith 是 John Smith", Name("", ["John Smith"]).match("John A. Smith") == 2)
    ok("邮箱 xmzhang", n.owns("xmzhang@pku.edu.cn") and n.owns("zhangxm@pku.edu.cn") and not n.owns("lizhang@pku.edu.cn"))


def paper(**k):
    p = dict(title="A test of protein folding in small cells under pressure", doi="10.1000/test.1", journal="Test Journal", authors=["Li Wang", "Bo Chen", "Xiaoming Zhang"], me=2, nauth=3, pages=0, is_pre=False, pre=[])
    p.update(k)
    return p


FILL = "\n".join("This line is ordinary body text about cells, folding, pressure and controls used in this work." for _ in range(12))
REFS = "\nReferences\n1. Smith J, Hill T. On the folding of things. Test Journal 1, 2 (2019)."


def check():
    import pdfcheck as C
    from who import Name
    n, d = Name("", ["Xiaoming Zhang"]), tempfile.mkdtemp()
    good = "A test of protein folding in small cells under pressure\nLi Wang1,3, Bo Chen1,3, Xiaoming Zhang2*\n1 One University. 3These authors contributed equally.\n*Corresponding author. Email: xmzhang@one.edu\nhttps://doi.org/10.1000/test.1\n" + FILL
    cases = [("正式版", [good, FILL, FILL], paper(), (True, "正式版")),
             ("预印本", [good.replace("https://doi.org/10.1000/test.1", "bioRxiv preprint doi: https://doi.org/10.1101/2020.01.01.123456"), FILL + REFS], paper(), (True, "预印本")),
             ("2007 年以前的 arXiv 编号", ["arXiv:hep-ph/0703042v2  18 Apr 2007\n" + good.replace("https://doi.org/10.1000/test.1", ""), FILL + REFS], paper(), (True, "预印本")),
             ("作者手稿", ["HHS Public Access\nAuthor manuscript\n" + good.replace("https://doi.org/10.1000/test.1", ""), FILL + REFS], paper(), (True, "作者手稿")),
             ("别的论文", ["Another story about rivers\nTom Hill\n" + FILL, FILL], paper(), False), ("补充材料", ["Supplementary Materials for\n" + good, FILL], paper(), False), ("试读页", [good], paper(pages=12), False),
             ("只有一页摘要", [good], paper(), False), ("两页摘要，没有参考文献", [good, FILL], paper(), False), ("两页的短文，参考文献没有标题", [good, FILL + "".join(f"\n[{i}] M.Hill and T.Lee, Phys. Rev. D{i}, 1 (2003)." for i in range(1, 7))], paper(), (True, "正式版")),
             ("两页摘要，只引了两篇", [good, FILL + "\n[1] M.Hill, Phys. Rev. D1, 1 (2003).\n[2] T.Lee, Phys. Rev. D2, 1 (2003)."], paper(), False), ("两页，写着全文有 9 页", [good, FILL + REFS], paper(pages=9), False),
             ("本来就只有两页的短讯", [good, FILL], paper(pages=2), (True, "正式版")), ("两页，有参考文献", [good, FILL + REFS], paper(), (True, "正式版")),
             ("只有一页摘要，登记的是文章编号、不是页码", [good], paper(pages=1), False), ("一页的社论", [good], paper(kind="editorial"), (True, "正式版")),
             ("会议摘要集里的一页", ["Biophysical Journal. Meeting Abstracts. Poster Session\n" + good + REFS], paper(), False), ("一整本会议摘要集", ["Book of Abstracts\n" + good] + [FILL] * 30, paper(), False),
             ("试读的头几页", [good, FILL, FILL + "\nThis is a preview of subscription content"], paper(pages=20), False), ("页数不到一半，又没有参考文献", [good, FILL, FILL], paper(pages=20), False),
             ("只是引用了它", ["Rivers and lakes of the north\nTom Hill, Ann Lee\n" + FILL + "\nReferences\n1. L. Wang, B. Chen, X. Zhang, A test of protein folding in small cells under pressure. Test Journal 1, 2 (2020).", FILL], paper(), False),
             ("题目很像的另一篇", ["A test of the protein folding in small cells under pressure\nLi Wang, Bo Chen, Xiaoming Zhang\nhttps://doi.org/10.1007/978-3-319-1_2\n" + FILL, FILL], paper(), False)]
    for name, pages, p, want in cases:
        f = os.path.join(d, "t.pdf")
        pdf(f, pages)
        t, m = C.read(f)
        r = C.check(t, p, m)
        ok(f"验真：{name} → {r}", r == want if isinstance(want, tuple) else r[0] is want)
        os.remove(f)
    q = paper(title="Folding under pressure: a new name for the same work", alt=["A test of protein folding in small cells under pressure"], doi="")
    pre = [good.replace("https://doi.org/10.1000/test.1", "arXiv:2005.04857v1 [cond-mat] 11 May 2020"), FILL + REFS]
    ok("按旧题目对上的，记下旧题目；下一次核对不留旧标记", C.check(pre, q) == (True, "预印本") and q["moved"] == q["alt"][0] and C.check([good, FILL + REFS], q := paper(moved="x")) == (True, "正式版") and "moved" not in q)
    r = C.role([good], n, 2, 3)
    ok(f"通讯作者 {r}", r["corr"] is True and not r["cofirst"])
    r = C.role([good], Name("", ["Bo Chen"]), 1, 3)
    ok(f"共同第一作者 {r}", r["cofirst"] and r["corr"] is False)
    i = C.ids(["Data availability. Maps are in EMDB under EMD-12345 and PDB code 7ABC; reads in GEO GSE123456; Zenodo 10.5281/zenodo.123456."])
    ok(f"数据库编号 {i}", i.get("EMDB") == ["12345"] and i.get("PDB") == ["7ABC"] and i.get("GEO") == ["GSE123456"] and i.get("仓库") == ["10.5281/zenodo.123456"])
    os.rmdir(d)


def rules():
    import data
    from works import PRE, drop, enough
    e = lambda **k: dict(dict(n=0, cite=0, unit=[], base=[], topic=False, dom=False, same=False), **k)
    ok("只有名字一样不能确认", not enough(e(), False))
    ok("只有作者编号一致不能确认", not enough(e(same=True, unit=["x"], topic=True), False))
    ok("互引 + 合作者 + 单位可以确认", enough(e(n=1, cite=1, unit=["x"]), False))
    ok("罕见名字 + 编号 + 已确认过的单位可以确认", enough(e(same=True, unit=["x"], base=["x"]), True))
    ok("单位只在论文库拼出来的履历里有的，不能靠它确认（混进来的论文会自己给自己作证）", not enough(e(same=True, unit=["x"]), True))
    ok("罕见名字：独自署名的论文，引用了他别的论文、单位和方向也对，可以确认", enough(e(cite=1, unit=["x"], base=["x"], topic=True), True) and not enough(e(cite=1, unit=["x"], base=["x"], topic=True), False) and not enough(e(cite=1, unit=["x"], topic=True), True))
    jg = lambda t, j, u="https://jglobal.jst.go.jp/detail?JGLOBAL_ID=1", **k: drop(dict(dict(title=t, type="article", doi=None, locations=[dict(landing_page_url=u)], primary_location=dict(source=dict(display_name=j))), **k))
    ok("日文题录不当成另一篇论文；日文期刊上的论文照收", "日文题录" in jg("STAR実験により測定したU+U衝突", "Physical Review C") and not jg("STAR実験により測定したU+U衝突", "日本物理学会誌") and not jg("STAR実験により測定したU+U衝突", "Physical Review C", doi="https://doi.org/10.1103/x")
       and not jg("Dilepton production in Au+Au collisions", "Physical Review C") and not jg("STAR実験により測定したU+U衝突", "Physical Review C", u="https://example.org/1"))
    ok("预印本编号", PRE.match("10.1101/2020.01.01.123456") and PRE.match("10.1101/123456") and not PRE.match("10.1101/gr.123456.107"))
    ok("更正不算论文", drop(dict(title="Correction to: A test", type="article")) != "")
    ok("声明存放的编号是自己的", data.mine("Data availability: reads were deposited in GEO under GSE123456.", "GSE123456") and not data.mine("We downloaded from GEO the previously published dataset GSE123456 for comparison.", "GSE123456"))


def misc():
    ok("文件夹名", safe_name('A/B test: does it work? <i>In vivo</i> "yes"') == "A-B test - does it work In vivo 'yes'")
    ok("文件夹名截断", len(safe_name("word " * 100, 80)) <= 80 and safe_name("One two (three, four, five", 16) == "One two (three" and safe_name("One two (three", 9) == "One two")
    ok("DOI", doi_of("https://doi.org/10.1038/Nature13306.") == "10.1038/nature13306")
    ok("题目归一", flat("Na<sub>v</sub>1.7 α–β") == flat("Nav1.7 α-β"))
    ok("只用正规来源", PIRATE.search("sci-hub.se") and PIRATE.search("libgen.rs") and not PIRATE.search("www.scidb.cn") and not PIRATE.search("www.science.org"))


def tiers():
    """期刊分档、作者类别、文件夹。"""
    import rank, report as R
    rank.T.clear()
    rank.T.update(issn={"1111-1111": [1, "新锐 1 区", 0], "2222-2222": [3, "JCR 名次", 2]}, name={flat("Journal of Tests"): [2, "中科院 2 区", 1]}, ccf={flat("Journal of Computing Tests"): [1, "CCF A 类"]},
                  conf=[[flat("Conference on Neural Test Systems"), "NTS", 1, "CCF A 类"]], jif={"1111-1111": ["12.3", "JCR 2025", "表"]}, src=["表"], zones=True)
    t = lambda **k: rank.of(dict(dict(journal="", issn=[], is_pre=False), **k))[0]
    ok("按 ISSN 分档", t(issn=["1111-1111"]) == 1 and t(issn=["2222-2222"]) == 3)
    ok("按刊名分档", t(journal="Journal of Tests") == 2)
    ok("预印本归 others", t(issn=["1111-1111"], is_pre=True) == 4)
    ok("分区表里没有的归 others", t(journal="Unknown Letters") == 4 and t() == 4)
    ok("会议按名称或缩写认", t(journal="2023 Conference on Neural Test Systems (NTS)") == 1 and t(journal="Proceedings of the 40th Meeting (NTS)") == 1)
    rank.T["name"].update({flat(a): [k, "新锐分区", 2] for a, k in (("Physical Review D", 2), ("Nature Structural & Molecular Biology", 1), ("Arthritis & Rheumatology", 1), ("Energy", 1), ("Science China Life Sciences", 1))})
    got = [t(journal=j) for j in ("Physical review. D. Particles, fields, gravitation, and cosmology/Physical review. D. Particles and fields", "Physical Review D - Particles, Fields, Gravitation and Cosmology", "Nature Structural Biology", "Arthritis and Rheumatism",
                                  "Science in China Series C: Life Sciences", "Energy/Environment", "Physical Review Fluids", "Nature Structural Notes")]
    ok(f"改过名的期刊，按现在的刊名分档 {got}", got == [2, 2, 1, 1, 1, 4, 4, 4] and "按现在的刊名 Nature Structural & Molecular Biology 查" in rank.of(dict(journal="Nature Structural Biology", issn=[]))[1])
    ok("新旧刊名对照表没有写错格式", len(rank.OLD) > 35 and all(a and b and a != rank._key(b) for a, b in rank.OLD.items()))
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cas.js"), encoding="utf-8") as f:
        js = f.read()
    same = lambda s: {tuple(x.strip().split(" > ")) for x in s.strip().splitlines() if " > " in x}
    ok("网页版（cas.js）里的新旧刊名对照表和这里一样", same(js.split("RENAMED = `")[1].split("`")[0]) == same(rank.RENAMED))
    keep = rank.T["conf"]
    rank.T["conf"] = [[flat(a), b, k, "表"] for a, b, k in (("International Conference on Machine Learning", "ICML", 1), ("IEEE/CVF Conference on Computer Vision and Pattern Recognition", "CVPR", 1), ("Conference on Computational Complexity", "CCC", 2), ("Hot Topics", "", 3),
                      ("ACM SIGKDD Conference on Knowledge Discovery and Data Mining", "KDD", 1), ("International Symposium on Computer Architecture", "ISCA", 1), ("Asian Conference on Machine Learning", "ACML", 3), ("International Conference on Data Engineering", "ICDE", 1), ("Pacific Rim International Conference on Artificial Intelligence", "PRICAI", 3))]
    got = [[t(journal=j) for j in x] for x in (
        ("2018 17th IEEE International Conference on Machine Learning and Applications (ICMLA)", "International Conference on Machine Learning and Cybernetics", "Chinese Control Conference (CCC)", "2019 IEEE/CVF Conference on Computer Vision and Pattern Recognition Workshops (CVPRW)",
         "International Conference on Distance Education (ICDE)", "International Conference on Computer Architecture", "International Conference on Artificial Intelligence"),
        ("Proceedings of the 37th International Conference on Machine Learning", "Thirty-Seventh International Conference on Machine Learning", "IEEE Computer Society Conference on Computer Vision and Pattern Recognition", "Computer Vision and Pattern Recognition", "CVPR 2020",
         "Proceedings of the 25th ACM SIGKDD International Conference on Knowledge Discovery & Data Mining", "2021 IEEE 37th International Conference on Data Engineering (ICDE)"),
        ("Conference on Computational Complexity (CCC)",), ("Asian Conference on Machine Learning",))]
    rank.T["conf"] = keep
    ok(f"会议要整个名字对得上：名字里含着大会议名字的、缩写碰巧一样的，都不算 {got}", got == [[4] * 7, [1] * 7, [2], [3]])
    ok("计算机期刊取分区和 CCF 里靠前的", t(journal="Journal of Computing Tests", issn=["2222-2222"]) == 1)
    ok("影响因子", rank.jif(dict(issn=["1111-1111"])).startswith("12.3") and "预印本" in rank.jif(dict(is_pre=True)))
    x = {}
    rank.read_jif("Journal,ISSN,EISSN,IF(2025)\nPHYSICAL REVIEW D,2470-0010,2470-0029,5.3\nNATURE STRUCTURAL & MOLECULAR BIOLOGY,1545-9993,,12.5\nABC,1-1,,9\n", "表", x)
    was = rank.T["jif"]
    rank.T["jif"] = x
    got = [rank.jif(dict(journal=j, issn=i)) for j, i in (("Physical Review D", []), ("Physical review. D. Particles, fields, gravitation, and cosmology/Physical review. D. Particles and fields", ["0556-2821"]), ("Nature Structural Biology", ["1072-8368"]), ("Physical Review Fluids", []), ("ABC", []))]
    rank.T["jif"] = was
    ok(f"影响因子：论文库没给刊号的按刊名查，改过名的按现在的刊名查，并写明 {got}", got == ["5.3（JCR 2025，表）", "5.3（JCR 2025，表；这本期刊现在叫 Physical Review D）", "12.5（JCR 2025，表；这本期刊现在叫 Nature Structural & Molecular Biology）", "没查到（不在 JCR 表里）", "没查到（不在 JCR 表里）"])
    rank.mine("3333-3333,A\nSome Journal,Top5%~20%\nOther Journal,Top20%~50%（3区）\nLast Journal,2区\n坏行\n")
    ok("用户自己的分档表：档次的几种写法都认", t(issn=["3333-3333"]) == 1 and [t(journal=x + " Journal") for x in ("Some", "Other", "Last")] == [2, 3, 2] and rank.cas(dict(journal="Last Journal", issn=[])) == (2, "2 区（照用户自己的分区表）"))
    grab, y, fq = rank.grab, __import__("time").localtime().tm_year, "Journal,ISSN,大类,大类分区,Top\n"
    tabs = {f"XR{y}-UTF8": "Journal,ISSN,EISSN,大类中文名,大类新锐分区,Top\nKept Letters,1000-0001,,经济学,1,Top\nNew Letters,1000-0011,,经济学,1,\n", f"FQBJCR{y - 1}-UTF8": fq.replace("ISSN", "ISSN/EISSN") + "Kept Letters,1000-0001/1000-0002,经济学,3 [9/20],否\n",
            f"FQBJCR{y - 3}-UTF8": fq + "KEPT LETTERS,1000-0001,经济学,4,否\nGone Letters,1000-0003,经济学,2,是\n", f"FQBJCR{y - 4}-UTF8": fq + "Gone Letters,1000-0003,经济学,1,是\nKept Letters,1000-0009,经济学,4,否\n"}
    rank.grab = lambda net, name: tabs.get(name, "")
    try:
        d = rank.build(None)
    finally:
        rank.grab = grab
    ok(f"几张分区表都有的，用中科院最新一版；没再收录的期刊，用最后一次收录它的那张表 {d['issn']}", d["issn"]["1000-0001"][0] == 3 and d["issn"]["1000-0003"][0] == 2 and f"中科院分区表 {y - 3} 年版（之后的版本没有收录）" in d["issn"]["1000-0003"][1] and not d["miss"])
    was = dict(rank.T)
    rank.T.clear()
    rank.T.update(d)
    k = rank.of(dict(journal="Kept Letters", issn=["1000-0009"], is_pre=False))
    Z = [rank.cas(dict(journal=j, issn=i, is_pre=x)) for j, i, x in (("Kept Letters", ["1000-0001"], False), ("Gone Letters", [], False), ("New Letters", ["1000-0011"], False), ("Kept Letters", [], True), ("", [], False))]
    g, h = dict(journal="New Letters", issn=["1000-0011"], is_pre=False), dict(journal="Unknown Letters", issn=[], is_pre=False)
    rank.grade(g), rank.grade(h)
    rank.T.clear()
    rank.T.update(was)
    ok(f"换过刊号的期刊：旧刊号只在往年的表里，刊名在新表里，用新表的 {k}", k[0] == 3)
    ok(f"论文写明中科院几区：哪个学科、哪一版、是不是 Top；停刊的、没收录的、预印本照实说 {Z}", Z == [(3, f"3 区（经济学，{y - 1} 年版）"), (2, f"2 区（经济学，{y - 3} 年版（之后的版本没有收录），Top 期刊）"), (0, "中科院分区表里没有这本期刊"), (0, "无（预印本，还没有发表在期刊上）"), (0, "没查到是哪本期刊")])
    ok(f"中科院没收录、新锐分区表里有的：文件夹按新锐分，中科院一栏照实写没有 {g}", g["tier"] == 1 and "新锐期刊分区表" in g["tier_why"] and g["zone"] == [0, "中科院分区表里没有这本期刊"])
    ok(f"下载清单里也写明照哪张表分的档，不然看不懂为什么在前 5% {R.zone(g), R.zone(h)}", R.zone(g) == f"中科院分区没有收录（{g['tier_why']}）" and R.zone(h) == "中科院分区没有收录" and h["tier"] == 4)
    p = lambda **k: dict(dict(role=[], maybe=False, me=1, nauth=5, ncorr=1), **k)
    ok("第一作者、通讯作者是主要作者", R.is_main(p(role=["共同第一作者"])) and R.is_main(p(role=["通讯作者"])) and not R.is_main(p()))
    ok("正文没下到、分不清作者类型的，写明没查清", R.unknown(p(maybe=True)) and R.role_text(p(maybe=True)).startswith("没查清") and not R.unknown(p(maybe=True, role2=True)))
    ok("最后作者、没人登记通讯：暂算主要作者", R.is_main(p(maybe=True, me=4, ncorr=0)) and not R.unknown(p(maybe=True, me=4, ncorr=0)) and "按惯例" in R.role_text(p(maybe=True, me=4, ncorr=0)))
    ok("按机构：第一作者单位算主要作者", R.is_main(p(role=["第一作者单位"], org=True)) and "参与单位" in R.role_text(p(org=True, norg=2)))


def public():
    """公开的全文：谁说的才算；只有摘要的、要订阅的不算。没下到的论文分成两份名单；人机协同停用。"""
    import types, fetch as F, report as R, run
    day = lambda y: {"timestamp": y * 1000}
    CC, EL, PN = "https://creativecommons.org/licenses/by/4.0/", "http://www.elsevier.com/open-access/userlicense/1.0/", "https://www.pnas.org/site/aboutpnas/licenses.xhtml"
    reg = {"10.1016/j.a": [("https://www.elsevier.com/tdm/userlicense/1.0/", "tdm", 0)], "10.1016/j.b": [(EL, "vor", 0)], "10.1016/j.c": [(EL, "am", 0)], "10.1016/j.d": [(EL, "vor", 9e9)], "10.1073/e": [(PN, "vor", 0)], "10.1038/f": [(CC, "vor", 0)]}
    net = types.SimpleNamespace(quota=None, json=lambda u, *a, **k: {"message": dict(DOI="x", license=[dict(URL=x, **{"content-version": v}, start=day(t)) for x, v, t in reg.get(u.split("/works/", 1)[-1], [])])})
    got = [F.licensed(net, "10.1016/j." + x) for x in "abcd"] + [F.licensed(net, "10.1073/e"), F.licensed(net, "10.1038/f")]
    ok(f"按许可证看公开没有：订阅的、日子没到的不算 {got}", got == ["", "正式版", "作者手稿", "", "正式版", "正式版"])
    ok("没查成和没有公开要分开", F.licensed(types.SimpleNamespace(json=lambda *a, **k: None), "10.1/x") is None)

    q = lambda **k: paper(**dict(dict(locs=[], links=[], pmcid="", pii="", date="2020-01-01", year=2020), **k))
    s = lambda p, l, lic="", mine=True: (p.update(locs=[l] if mine else []), F.spot(net, p, l, lic))[1]
    loc = lambda u, v="publishedVersion", **k: dict(dict(pdf=u, page="", oa=True, ver=v, lic=""), **k)
    P = q(doi="10.1038/s41586-020-1234-5", journal="Nature")
    home = "https://www.nature.com/articles/s41586-020-1234-5.pdf"
    ok("论文库现在登记为公开的出版社页面算", (s(P, loc(home)) or {}).get("v") == "正式版")
    ok("别家抄来的旧登记不算", s(P, loc(home), mine=False) is None)
    ok("有许可证的，谁登记的都算", (s(P, loc(home), "正式版", mine=False) or {}).get("s") is True)
    ok("只有摘要的网站不算", all(s(P, loc(u)) is None for u in ("https://ideas.repec.org/a/x.html", "https://www.econbiz.de/Record/1", "https://www.semanticscholar.org/paper/1", "https://vlex.com/1", "https://www.jstor.org/stable/1", "https://kns.cnki.net/1", "http://jglobal.jst.go.jp/public/1")))
    ok("别家出版社网站上的同题记录（多半是会议摘要）不算", s(P, loc("https://www.cell.com/biophysj/fulltext/S0006-3495(20)30001-1"), mine=False) is None)
    ok("没登记为公开的、盗版网站的不算", s(P, loc(home, oa=False)) is None and s(P, loc("https://sci-hub.se/10.1038/x")) is None)
    ok("Elsevier 的没登记许可证就不算", s(q(doi="10.1016/j.eap.2025.09.030", pii="S0313592625001234", journal="Economic Analysis and Policy"), loc("https://www.sciencedirect.com/science/article/pii/S0313592625001234")) is None)
    ok("SSRN：有 DOI 才算有全文", (s(P, loc("https://doi.org/10.2139/ssrn.123456", "submittedVersion")) or {}).get("u") == "https://papers.ssrn.com/sol3/papers.cfm?abstract_id=123456" and F.ssrn("https://papers.ssrn.com/abstract=123456") == "")
    page = "https://papers.ssrn.com/sol3/papers.cfm?abstract_id="
    known = types.SimpleNamespace(json=lambda u, *a, **k: {"message": dict(DOI="x")} if u.endswith("ssrn.555555") else None)
    pg = lambda n: F.spot(known, P, dict(pdf=None, page=page + n, oa=True, ver="submittedVersion"), "")
    ok("SSRN 的网页：有 DOI 的才算，没有的多半只有摘要", (pg("555555") or {}).get("u") == page + "555555" and pg("666666") is None)
    ok("预印本网站上的才叫预印本，别处的版本不明", s(P, loc("https://www.biorxiv.org/content/a.pdf", "submittedVersion"))["v"] == "预印本" and s(P, loc("https://repo.x.edu/handle/1/2", "submittedVersion"))["v"] == "版本不明")
    ok("arXiv 上的就是预印本，不管论文库写的是什么", [s(P, loc("http://arxiv.org/pdf/1109.5577", v), mine=m)["v"] for v, m in (("", False), ("acceptedVersion", True), ("submittedVersion", True))] == ["预印本"] * 3 and s(P, loc("https://www.econstor.eu/bitstream/1/a.pdf", ""), mine=False)["v"] == "全文")
    ok("另一个 DOI，看不出是预印本的不算", s(P, loc("https://doi.org/10.17632/abcd.1", "")) is None)
    ok("机构库里的手稿算", (s(P, loc("https://repo.x.edu/bitstream/1/a.pdf", "acceptedVersion")) or {}).get("v") == "作者手稿")

    sci = lambda n=5, **k: F.science(types.SimpleNamespace(json=lambda *a, **b: {"message": {"reference-count": n}}), q(**dict(dict(doi="10.1126/science.aau2596", date="2018-07-26"), **k)))
    ok("Science：满一年的研究论文才算注册免费", sci() and sci(doi="10.1126/scitranslmed.x1", pages=9) and not sci(date=__import__("time").strftime("%Y-%m-%d")) and not sci(date="") and not sci(date="1995-01-01") and not sci(kind="review") and not sci(pages=2) and sci(45, pages=1) and not sci(doi="10.1126/sciadv.abc1"))
    L = F.pdf_links('<meta name="citation_pdf_url" content="https://j.org/x/article/view/5818/pdf"/>', "https://j.org/x/article/view/5818"), F.pdf_links('<a class="obj_galley_link pdf" href="/x/article/view/12/34">PDF</a>', "https://j.org/x/article/view/12"), F.pdf_links('<a href="/a/b.pdf">PDF</a>', "https://k.org/1")
    ok(f"期刊网页上的 PDF 地址：OJS 的换成真正的文件 {L}", L == (["https://j.org/x/article/download/5818/pdf"], ["https://j.org/x/article/download/12/34"], ["https://k.org/a/b.pdf"]))
    e = lambda v, u, good=False, t=(), **k: dict(dict(v=v, u=u, by="x", s=good, t=list(t)), **k)
    h = lambda pub, saw=None, **k: (F.by_hand(dict(doi="10.1/x", pub=pub, saw=saw or {}, **k)) or {}).get("url")
    ok("挑最好的一个：有许可证的正式版在前，预印本在后", h([e("预印本", "p", True), e("作者手稿", "m"), e("正式版", "v", True)]) == "v" and h([e("预印本", "p", True), e("作者手稿", "m")]) == "m")
    ok("脚本打开看过、那里没有全文的不算", h([e("正式版", "v", t=["a"])], {"a": "网页上没有可下载的 PDF"}) is None and h([e("正式版", "v", t=["a"])], {"a": "不是全文：只有 1 页"}) is None)
    ok("网页上写着要订阅的不算", h([e("正式版", "v", t=["a", "b"])], {"a": "网页上没有可下载的 PDF（要订阅或登录）", "b": "要人机验证"}) is None)
    ok("脚本被拦、连不上的照样算公开", h([e("正式版", "v", t=["a"])], {"a": "要人机验证"}) == "v" and h([e("正式版", "v", t=["a"])], {"a": "连不上"}) == "v")
    ok("有许可证、只是网址变了的，给文章页面", h([e("正式版", "v", True, ["a"])], {"a": "没有这个页面"}) == "https://doi.org/10.1/x")
    ok("脚本已经从那里下到了的，不再请用户去同一个地方下", h([e("全文", "w", t=["w"]), e("预印本", "p", t=["p"])], {"w": "拿到预印本", "p": "要人机验证"}, file="x") == "p" and h([e("全文", "w", t=["w"])], {"w": "拿到预印本"}, file="x") is None)
    ok("AI 看到有全文的算", h([], said=["https://repo.y.edu/1"]) == "https://repo.y.edu/1" and h([]) is None)
    ok("题目一样、作者对得上才是同一篇", F.same(paper(), "A Test of Protein Folding in Small Cells under Pressure", ["Wang L", "Chen B", "Zhang X"]) and not F.same(paper(), "A test of protein folding in small cells under pressure", ["Tom Hill", "Ann Lee"])
       and not F.same(paper(), "Correction: A test of protein folding in small cells under pressure", ["Li Wang", "Bo Chen", "Xiaoming Zhang"]) and not F.same(paper(), "A test of rivers", ["Li Wang", "Bo Chen", "Xiaoming Zhang"]))
    ok("哪些是出版社的网站、哪些看网址就知道是文件", F.PAY.search("www.sciencedirect.com") and F.PAY.search("onlinelibrary.wiley.com") and not F.PAY.search("repo.x.edu") and F.FILE.search("https://x.edu/a.pdf") and F.FILE.search("https://escholarship.org/content/qt1/x") and not F.FILE.search("https://x.edu/paper/1"))

    b = lambda i, **k: dict(dict(n=i, title=f"论文{i}", doi=f"10.1/{i}", journal="某期刊", year=2020 - i, tier=1, status="确认", use=True, is_pre=False, searched="AI"), **k)
    open_ = lambda v="正式版", u="https://a.org/1", **k: dict(ver=v, url=u, by="x", **k)
    rp = lambda *L: R.reply(dict(papers=list(L)))
    two = rp(b(1, hand=open_()), b(2, tier=2), b(3, file="x", ver="正式版"), b(4, file="x", ver="预印本"), b(5), b(6, tier=4, journal=""))
    ok("没有下载到的：先说一共几篇，再分两份，每份按四个档次列", two == "有4篇论文没有下载到：\n\n这1篇论文，需要过人机验证，所以你可以手动下载：\nTop5%（1区）期刊：\n- 论文1 (某期刊, 2019)\n  https://a.org/1\n\n"
       "另外，还有3篇论文，无法通过公开网络下载，这几篇论文的名字是：\nTop5%（1区）期刊：\n- 论文5 (某期刊, 2015)\n\nTop5%~20%（2区）期刊：\n- 论文2 (某期刊, 2018)\n\nothers 期刊：\n- 论文6 (2014)")
    ok("都没有公开全文时，一句话说清", rp(b(2), b(3, tier=3)) == "有2篇论文没有下载到，都无法通过公开网络下载：\nTop5%（1区）期刊：\n- 论文2 (某期刊, 2018)\n\nTop20%~50%（3区）期刊：\n- 论文3 (某期刊, 2017)")
    ok("都能手动下载时，不提另一份", rp(b(1, hand=open_())) == "有1篇论文没有下载到：\n\n这1篇论文，需要过人机验证，所以你可以手动下载：\nTop5%（1区）期刊：\n- 论文1 (某期刊, 2019)\n  https://a.org/1")
    ok("没有缺的就没有名单；已经下到预印本的，不算没有下载到", rp(b(3, file="x", ver="正式版")) == "" and rp(b(4, file="x", ver="预印本", hand=open_())) == "")
    ok("还没做网页搜索的带星号", "- 论文2 (某期刊, 2018) *\n" in rp(b(2, searched=None)) and "接着搜" in rp(b(2, searched=None)) and "*" not in rp(b(2)))
    ok("要注册的、不是正式版的，注明", "(某期刊, 2019)（要先免费注册登录）\n" in rp(b(1, hand=open_(login=True))) and "（这是作者手稿）" in rp(b(1, hand=open_("作者手稿"))) and "这是" not in rp(b(1, hand=open_("版本不明"))))
    better = lambda v, by="论文库登记为公开", have="预印本": bool(R.hand(b(4, file="x", ver=have, hand=dict(open_(v), by=by))))
    ok("手上已有预印本的：正式版、作者手稿、PMC 上的全文才算更好，说不清是哪个版本的不算", [better(v) for v in ("正式版", "作者手稿", "全文", "版本不明", "预印本")] == [True, True, False, False, False] and better("全文", "PMC") and better("正式版", have="作者手稿") and not better("作者手稿", have="作者手稿") and not better("全文", "PMC", "作者手稿")
       and R.hand(b(4, file="x", ver="预印本", hand=open_("作者手稿", "http://arxiv.org/pdf/1109.5577"))) is None)
    many = rp(*[b(i, year=2000) for i in range(1, R.MOST + 6)])
    ok("名单太长时，其余的看 Word 清单", many.count("\n- ") == R.MOST and "还有 5 篇，都在「" in many and R.TAIL + ".docx」里" in many)
    rank_, W = __import__("rank"), dict(kind="person", zh="", en=["A B"], name="某人", mails=[], orcid="", ids=["A1"], topics=["x"], why="测试")
    rank_.T.update(zones=True)
    g = lambda i, **k: b(i, **dict(dict(role=["第一作者"], maybe=False, me=0, nauth=2, ncorr=1, units=["U"], authors=["A B"], why="只有：x", need=True), **k))
    S1 = lambda asked=0, **k: dict(who=W, opt=dict(role="all", tier=4, data=False), miss=[], other=[], asked=asked, papers=[g(1, hand=open_()), g(2, searched=None), g(3, **k)])
    s1 = lambda asked=0, final=False, **k: R.summary(S1(asked, **k), "D", final)
    ok("还没逐篇搜过：先让 AI 去搜，不给要发给用户的话", "全网搜索" in s1() and "【回复用户】" not in s1() and "还不要回复用户" in s1())
    ok("搜够了、或者没法搜了：给出要原样发给用户的整段话", all("【回复用户】" in x and "【下一步】" not in x and f"\n{R.LINE}\n某人的论文下载完了，保存在：\nD\n\n选中 3 篇，已下载 0 篇，没有下载到 3 篇。\n" in x
                                             and "\n有3篇论文没有下载到：\n\n这1篇论文，需要过人机验证，所以你可以手动下载：\nTop5%（1区）期刊：\n- 论文1" in x and "另外，还有2篇论文，无法通过公开网络下载" in x for x in (s1(R.SEARCH), s1(final=True))))
    ok("汇报里不再提人机协同", all("人机协同" not in x and "run.py human" not in x for x in (s1(), s1(final=True))))
    ok("待核的只催一次，催完之前不给要发给用户的话", "判断待核" in s1(final=True, status="待核") and "【回复用户】" not in s1(final=True, status="待核") and "判断待核" not in s1(final=True, status="待核", left=True)
       and "另有 1 篇拿不准是不是本人的，没有算进去" in s1(final=True, status="待核", left=True))
    ok("待核的写明这篇上的署名和作者人数，AI 才好判断", "|He, L.|U|100以上|Q|x" in s1(status="待核", authors=["P", "He, L.", "Q"], me=1, nauth=100, many=True) and "|A B|U|2|A B|x" in s1(status="待核"))
    full = R.message(dict(S1(), papers=[g(1, file="x", ver="正式版"), g(2, file="x", ver="预印本", tier=4, hand=open_())]), "D")
    ok("全部下载到了的说法 " + full, "选中 2 篇，已下载 2 篇（正式版 1 篇，预印本 1 篇），全部下载到了。\n\n已下载的论文按期刊档次放在这几个文件夹里：\n- Top5%（1区）：1 篇\n- others：1 篇\n" in full and "没有下载到" not in full and "有 1 篇是预印本或作者手稿" in full)
    half = R.summary(dict(S1(), half=True), "D")
    ok("中途停下的照实说，不催 AI 做别的，也不列名单", "停在中途，还没有下完" in half and "还没下到 3 篇" in half and "下载完了" not in half and "没有下载到" not in half and "全网搜索" not in half and "【回复用户】" in half)
    fix = dict(news=dict(when="2026-12-29", out=None, miss=[], items=[dict(kind="更正", doi="10.1000/c", title="C")]))
    S = [R.message(dict(S1(), half=h, papers=[g(1, file="x", ver="正式版", news=dict(when="2026-12-29", out=None, miss=[], items=[])), g(2, **fix)]), "D") for h in (None, True)]
    ok("没下到的那篇发表过更正的，最后的话里说一声；中途停下的说「还没下到」", "2026-12-29 核验：没有下载到的论文里，1 篇发表过更正（论文2" in S[0] and "2026-12-29 核验：还没下到的论文里，1 篇发表过更正（论文2" in S[1])
    ok("人机协同已停用", run.HUMAN is False)
    say, out = run.say, []
    run.say = out.append
    try:
        run.human_(types.SimpleNamespace(dir="没有这个文件夹"))
    finally:
        run.say = say
    ok("人机协同的命令只说明已停用，不执行", len(out) == 1 and "已经停用" in out[0])


def folders():
    """文件夹：主文件夹 / 档次 / 发表时间_期刊_题目，只有四个档次；一篇论文都没有的不建；以前的结构、以前的名字自动搬过来改好；该放的地方变了要搬。"""
    import shutil, rank, run
    from common import write_json
    rank.T.update(zones=True)
    base = tempfile.mkdtemp()
    join, four = os.path.join, ["Top5%（1区）", "Top5%~20%（2区）", "Top20%~50%（3区）", "others"]
    name = lambda i: f"2020-03-1{i}_J_Paper No. {i}"             # 题目要短：有的电脑临时文件夹的路径很长，长题目会被截短
    body = lambda i, mark="": f"{mark}2020-03-1{i}_Paper No. {i}.pdf"

    spot = lambda *a: join(run.rec(base), *a[1:]) if a[:1] == ("_记录",) else join(base, *a)

    def put(*a):
        os.makedirs(os.path.dirname(spot(*a)), exist_ok=True)
        open(spot(*a), "w").close()
        return spot(*a)
    here, doc = lambda *a: sorted(os.listdir(spot(*a))), "某人的论文下载清单(必看).docx"
    try:
        ok("只有四个档次", list(rank.NAME.values()) == four)
        P = [dict(n=i, title=f"Paper No. {i}", doi=f"10.1/{i}", journal="J", issn=[], date=f"2020-03-1{i}", year=2020, is_pre=False, status="确认", why="", role=r, maybe=m, me=1, nauth=5, ncorr=1, tier=t, authors=["A B"], units=["U"])
             for i, (r, m, t) in enumerate([(["第一作者"], False, 1), ([], False, 2), ([], True, 4), (["通讯作者"], False, 3)], 1)]
        S = dict(layout=2, who=dict(kind="person", zh="", en=["A B"], name="某人", mails=[], orcid="", ids=["A1"], topics=["x"], why="测试"), opt=dict(role="main", tier=2, data=False, max_mb=50, paper_mb=100), papers=P, other=[], miss=[], ranked=rank.RULES)
        J = run.Job(base, S, None)
        L = J.select()
        ok("只要主要作者 + 方案2（前 20%）", [p["n"] for p in L] == [1] and "不是主要作者" in P[1]["skip"] and "档次" in P[3]["skip"])
        S["opt"].update(role="all", tier=4)
        ok("方案4：所有论文", len(J.select()) == 4)
        os.makedirs(J.stage, exist_ok=True)
        for p in (P[0], P[2]):
            p["file"], p["ver"] = join(J.stage, f"{p['n']}.pdf"), "正式版"
            open(p["file"], "w").close()
            d = J.folder(p)
            ok("用到了才建文件夹", not os.path.exists(d))
            J.put(p)
            J.note(p)
        ok(f"文件夹层级：档次 / 发表时间_期刊_题目，不管第几作者；正文叫发表时间_题目 {P[0]['file']}", P[0]["file"] == join(base, four[0], name(1), body(1)) and P[2]["file"] == join(base, "others", name(3), body(3)) and os.path.isfile(P[2]["file"]))
        with open(join(base, four[0], name(1), "info.txt"), encoding="utf-8-sig") as f:
            text = f.read()
        ok(f"info.txt 前六行 {text[:60]}", [x.split("：")[0] for x in text.splitlines()[:6]] == ["题目", "DOI", "期刊名字", "期刊影响因子", "发表时间", "作者类型"] and "作者类别" not in text)
        J.note(P[1])
        J.finish()
        ok(f"主文件夹里只有用到的档次、Word 清单 {here()}", here() == [four[0], "others", doc])

        P[1].update(data=[dict(kind="原始数据", name="a.csv", size=1, state="已下载", url="u")])
        put("_记录", "没下到正文", name(2), "原始数据", "a.csv")
        ok("没下到正文、只有补充文件的，不放进档次文件夹", J.folder(P[1]) == spot("_记录", "没下到正文", name(2)))
        P[1].update(file=join(J.stage, "2.pdf"), ver="正式版")
        os.makedirs(J.stage, exist_ok=True)
        open(P[1]["file"], "w").close()
        J.put(P[1])
        ok("后来下到了正文，连补充文件一起搬进档次文件夹", here(four[1], name(2)) == [body(2), "原始数据"])
        P[0]["tier"], P[2]["status"] = 3, "待核"
        J.finish()
        ok("档次变了会搬，空了的档次文件夹不留；拿不准的不混进来", here() == [four[2], four[1], doc] and os.path.isfile(P[0]["file"]) and here("_记录", "待核") == [name(3)] and os.path.isfile(P[2]["file"]))
        P[2].update(status="排除", use=False)
        J.finish()
        ok("不是本人的只搬走，不删", here("_记录", "不是本人", name(3))[0] == body(3) and not os.path.exists(spot("_记录", "待核")))

        P[1]["news"] = dict(when="2026-12-29", out=True, by=["Crossref"], items=[dict(kind="撤稿", doi="10.1/r", title="Retraction: Paper No. 2", date="2021-01-01")], miss=[], odd=False)
        P[0]["news"] = dict(when="2026-12-29", out=False, by=[], items=[dict(kind="更正", doi="10.1/c", title="Correction", date="2021-01-01")], miss=[], odd=False)
        J.finish()
        ok(f"查到撤稿：文件夹和 PDF 都打上标记，写明核验日期；更正只标在 PDF 上 {here(four[1])}", here(four[1]) == ["[RETRACTED]" + name(2)] and os.path.basename(P[1]["file"]) == body(2, "[RETRACTED][核验2026-12-29]") and os.path.isfile(P[1]["file"])
           and here(four[2]) == [name(1)] and os.path.basename(P[0]["file"]) == body(1, "[CORRECTED][核验2026-12-29]") and os.path.isfile(P[0]["file"]))
        P[0].pop("news"), P[1].pop("news")
        J.finish()
        ok("撤稿登记撤销了，标记也去掉", here(four[1]) == [name(2)] and os.path.basename(P[1]["file"]) == body(2) and os.path.isfile(P[1]["file"]))

        def back(p, *a):                                # 变回以前的版本下载的样子：文件夹只叫题目，正文叫 Paper.pdf
            d = join(base, *a, p["title"])
            os.makedirs(os.path.dirname(d), exist_ok=True)
            up = os.path.dirname(p["dir"])
            shutil.move(p["dir"], d)
            if not os.listdir(up):
                os.rmdir(up)
            os.rename(join(d, os.path.basename(p["file"])), join(d, "Paper.pdf"))
            p.update(dir=d, file=join(d, "Paper.pdf"))
        for p, a in zip(P, (("Top20%~50%",), ("Top5%~20%",), ("_记录", "不是本人"))):      # 8.0
            back(p, *a)
        put("Top5%~20%", "用户自己的检查结果", "x.docx")
        J = run.Job(base, S, None)
        J.finish()
        ok(f"旧的档次文件夹整个改名，用户自己放在里面的东西跟着走 {here(four[1])}", here(four[1]) == [name(2), "用户自己的检查结果"] and here(four[1], "用户自己的检查结果") == ["x.docx"])
        rename, os.rename = os.rename, lambda a, b: (_ for _ in ()).throw(PermissionError()) if os.path.basename(a) == "Top5%~20%" else rename(a, b)
        try:                                            # 里面有文件正开着，整个改不了名：论文一篇一篇搬，别的东西留在原处
            rename(join(base, four[1]), join(base, "Top5%~20%"))
            for k in ("dir", "file"):
                P[1][k] = P[1][k].replace(four[1], "Top5%~20%")
            J.finish()
        finally:
            os.rename = rename
        ok(f"整个改不了名的，论文照样搬过去，用户的东西一个不少 {here()}", here(four[1]) == [name(2)] and here("Top5%~20%") == ["用户自己的检查结果"] and os.path.isfile(P[1]["file"]))
        shutil.rmtree(join(base, "Top5%~20%"))
        S.pop("ranked")
        rank.T["name"]["j"] = [2, "中科院分区表 2025 年版：化学 2 区", 0]
        P[0]["tier_why"] = "中科院分区（用你的密钥从 easyScholar 查到）：化学 3 区"
        J.finish()
        ok(f"旧版本按别的规则分的档，照现在的分区表重算；用户的密钥查来的留着 {[p['tier'] for p in P]}", [p["tier"] for p in P[:2]] == [3, 2] and P[1]["zone"][0] == 2 and S["ranked"] == rank.RULES and "2 区（化学，2025 年版）" in open(join(P[1]["dir"], "info.txt"), encoding="utf-8-sig").read())
        rank.T["name"]["j"] = [3, "照用户自己的分区表", -1]
        J.finish()
        a = P[1]["tier"], P[1]["zone"][0]
        J.finish(again=True)
        ok(f"用户说「重新分档」：刚放的分区表马上起作用，info.txt 也改过来；没说就不动 {a}", a == (2, 2) and P[1]["tier"] == 3 and P[1]["dir"] == join(base, four[2], name(2)) and "3 区（照用户自己的分区表）" in open(join(P[1]["dir"], "info.txt"), encoding="utf-8-sig").read())
        rank.T["name"].pop("j")
        P[1]["tier"] = 2
        J.finish()
        ok(f"8.0 下载的：档次文件夹、论文文件夹、正文都改成现在的名字 {here()}", here() == [four[2], four[1], doc] and [p["file"] for p in P[:2]] == [join(base, four[2], name(1), body(1)), join(base, four[1], name(2), body(2))] and all(os.path.isfile(p["file"]) for p in P[:3])
           and "发表时间：2020-03-11" in open(join(P[0]["dir"], "info.txt"), encoding="utf-8-sig").read())
        for p, a in ((P[0], ("主要作者", "Top20%~50%")), (P[1], ("辅助作者", "Top5%~20%")), (P[2], ("_待核", "_不是本人"))):      # 2.2 和更早版本的结构
            back(p, *a)
        put("_论文清单.csv"), put("_没下到.csv"), put("_没下到_101112.csv"), put("主要作者", "Top5%", ".DS_Store"), put("用户自己的笔记.txt")
        os.makedirs(join(base, "辅助作者", "others"))
        J = run.Job(base, S, None)
        J.finish()
        ok(f"以前的结构自动搬成四个档次，用户自己的文件不动 {here()}", here() == [four[2], four[1], doc, "用户自己的笔记.txt"] and all(os.path.isfile(p["file"]) for p in P[:3]) and S["stuck"] == 0)
        ok("明细表和记录放在一起，不在结果文件夹里", {"论文清单.csv", "没下到.csv", "没收的记录.csv"} <= set(here("_记录")))
        write_json(run.state_file(base), S)
        copy = tempfile.mkdtemp()
        try:                                            # 复制了一份：在副本上做，只动副本；原来那份一个文件都不能少
            shutil.copytree(base, join(copy, "副本"))
            was = sorted(r + "/" + x for r, _, ff in os.walk(base) for x in ff)
            S2 = run.state(join(copy, "副本"))
            S2["papers"][0]["tier"] = 1
            run.Job(join(copy, "副本"), S2, None).finish()
            ok("结果文件夹复制或搬家以后：只动自己这份，照样认得", sorted(r + "/" + x for r, _, ff in os.walk(base) for x in ff) == was and S2["papers"][0]["file"] == join(copy, "副本", four[0], name(1), body(1)) and os.path.isfile(S2["papers"][0]["file"]))
        finally:
            shutil.rmtree(copy, ignore_errors=True)
        ok("路径没变的不改", run.state(base)["papers"][0]["dir"] == P[0]["dir"] and run.LAYER >= set(four))
        shift, run.shift = run.shift, lambda a, b: False
        try:
            P[0]["tier"] = 1
            text = J.finish()
        finally:
            run.shift = shift
        ok("有文件正开着、搬不动的，要说出来", S["stuck"] == 1 and "关掉打开着的 PDF" in text and os.path.isfile(P[0]["file"]))
        ok("方案的写法", run.parse_plan("2") == (2, False) and run.parse_plan("方案4") == (4, False) and run.parse_plan("1b") == (2, True) and run.parse_plan("方案2D") == (4, False))
    finally:
        shutil.rmtree(base, ignore_errors=True)


def listing():
    """下载清单：是能打开的 Word 文件，已下载的、没有下载到的都按四个档次分组；怪字符不会弄坏文件；正被 Word 开着时另存一份。"""
    import shutil, zipfile, xml.etree.ElementTree as ET, rank, report as R, word as X
    rank.T.update(zones=True)
    base = tempfile.mkdtemp()
    try:
        g = lambda i, **k: dict(dict(n=i, title=f"论文{i}", doi=f"10.1/{i}", journal="某期刊", date="2020", year=2020 - i, tier=1, status="确认", use=True, is_pre=False, searched="AI", role=["第一作者"], maybe=False, me=0, nauth=2, ncorr=1, units=["U"], authors=["A B"], why="只有：合作者"), **k)
        P = [g(1, file="x", ver="正式版", zone=[1, "1 区（化学，2025 年版，Top 期刊）"], cited=7, news=dict(when="2026-12-29", out=False, by=[], items=[dict(kind="更正", doi="10.1/c", title="Correction", date="2021-01-01", file="勘误.pdf")], odd=False, miss=[]),
               data=[dict(kind="补充材料", name=f"s{k}.pdf", url="https://c.org/s", state="已下载", size=5, src="期刊网页") for k in range(3)], supp_url="https://c.org/s", supp_why="网站要过人机验证", supp_note="Source Data 没有下载到（……）"), g(2, file="x", ver="预印本", tier=4, news=dict(when="2026-12-29", out=False, by=[], items=[], odd=False, miss=[]), hand=dict(ver="正式版", url="https://b.org/2", by="x", login=True)), g(3, tier=2, hand=dict(ver="正式版", url="https://a.org/a b?x=1&y=<2>", by="x")),
             g(4, tier=3, title="A < B & C\x0b “x”", doi="10.1002/(sici)1<1::aid-x>3.0.co;2-#", searched=None), g(5, status="待核", tier=1), g(6, use=False, skip="不在这次选的范围里", title="没选中的")]
        S = dict(who=dict(kind="person", zh="某人", en=["A B"], name="某人", home_name="One University", orcid="", ids=["A1"], topics=["x"], why="测试"), opt=dict(role="all", tier=4, data=True, max_mb=100, paper_mb=0), papers=P, other=[dict(kind="多半是同名", title="t", doi="", year=1)], miss=["CORE"])
        with open(os.path.join(base, "下载清单.docx"), "w") as h:      # 8.2 留下的清单
            h.write("旧")
        S["doc"], doc = "下载清单.docx", "某人的论文下载清单(必看).docx"
        R.tables(S, base)
        f = os.path.join(base, doc)
        ok("XML 里不能有的字符去掉", X.esc("a\x00b\ud800c\ufffe<&>\"") == "abc&lt;&amp;&gt;&quot;" and X.esc(None) == "" and X.esc("中文 😀") == "中文 😀")
        ok("估算字宽：汉字一个字宽，西文半个", X.width("影响因子 9.5", 10) == 60)
        ok("清单是 Word 文件，主文件夹里没有别的清单", sorted(os.listdir(base)) == [doc] and S["doc"] == doc)
        with zipfile.ZipFile(f) as z:
            ok("压缩包没坏", z.testzip() is None and "word/document.xml" in z.namelist())
            xml = {n: ET.fromstring(z.read(n)) for n in z.namelist() if not n.endswith((".png", ".jpg"))}      # 有一份 XML 写错了就会报错
            png = z.read("word/media/creator.png")
        ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
        text = "\n".join("".join(t.text or "" for t in p.iter(ns + "t")) for p in xml["word/document.xml"].iter(ns + "p"))
        at = [text.find(x) for x in ("某人的论文下载清单", "合计", "一、某人学术成果分析报告", "1. 基本情况", "指标", "数量", "检索到的论文", "CNS正刊论文", "中科院一区论文", "撤稿论文", "发表勘误的论文", R.CAUTION, "二、已下载的论文（2 篇）", "Top5%（1区）期刊　1 篇", "[CORRECTED] 论文1", "中科院 1 区 Top", "补充材料 3 个", "Source Data 没有下载到（网站要过人机验证）", "2026-12-29 核验：勘误 1 份（已下载 1 份）", "others 期刊　1 篇", "论文2", "三、没有下载到的论文（2 篇）", "需要过人机验证，可以手动下载（1 篇）", "Top5%~20%（2区）期刊　1 篇", "论文3", "无法通过公开网络下载（1 篇）",
                                     "Top20%~50%（3区）期刊　1 篇", "A < B & C", "四、拿不准是不是本人的论文（1 篇）", "论文5", "现有证据只有：合作者", "如果您知道论文造假方法，请给我发邮件：daokedaoscience@gmail.com，告诉我", "有什么bug", "没有从中赚1分钱", "道高一尺 魔高一丈", "欢迎微信扫码打赏几块钱")]
        ok(f"清单的内容和顺序 {at}", -1 not in at and at == sorted(at) and "没选中的" not in text and not any(x in text for x in ("说明", "没有查到撤稿", "_记录")))
        q = [r for r in xml["word/document.xml"].iter(ns + "r") if "".join(t.text or "" for t in r.iter(ns + "t")) == R.EMAIL]
        ok("结尾：邮箱是红色二号字、黄色底；赞赏码居中，照原图缩小一半", len(q) == 1 and [next(q[0].iter(ns + k)).get(ns + "val") for k in ("color", "sz", "highlight")] == ["FF0000", "44", "yellow"] and X.jpg_size(X.slurp(X.PRAISE)) == (614, 563)
           and [(p.find(ns + "pPr/" + ns + "jc").get(ns + "val"), next(p.iter("{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}extent")).get("cx")) for p in list(xml["word/document.xml"].iter(ns + "p"))[-1:]] == [("center", str(int(614 / 96 * 2.54 / 2 * 360000)))])
        ink = {"".join(t.text or "" for t in q.iter(ns + "t")): next((c.get(ns + "val") for c in q.iter(ns + "color")), "") for q in xml["word/document.xml"].iter(ns + "r")}
        ok("核验那一行的颜色：查到勘误的才写，没有查到问题的不写", [next((c for s, c in ink.items() if s.startswith("2026-12-29 核验：" + x)), None) for x in ("勘误", "没有查到")] == [X.AMBER, None])
        ids = {x.get("Id"): x.get("Target") for x in xml["word/_rels/document.xml.rels"]}
        first, head = next(xml["word/document.xml"].iter(ns + "p")), xml["word/header1.xml"]
        with open(X.FACE, "rb") as h:
            ok("第一页最上面居中放头像", png == h.read() and next(first.iter(ns + "drawing"), None) is not None and next(first.iter(ns + "jc")).get(ns + "val") == "center" and ids["face"] == "media/creator.png" and ids["top"] == "header1.xml")
        ok("标题下面写用哪一版下载的，不写方案几", f"　|　用DaoPaperDownload {VERSION}版下载　|　" in text and "方案4" not in text and "这次下载的范围" not in text)
        ok("每页页眉：头像加上版本号和名字", next(head.iter(ns + "drawing"), None) is not None and "".join(x.text or "" for x in head.iter(ns + "t")).strip() == f"道可道Science · DaoPaperDownload {VERSION}版本 · 某人的论文下载清单" and [x.get("Target") for x in xml["word/_rels/header1.xml.rels"]] == ["media/creator.png"])
        face, X.FACE = X.FACE, os.path.join(base, "没有这个图")
        try:
            q = R.listing(S).save(os.path.join(base, "无头像.docx"))
            with zipfile.ZipFile(q) as z:
                ok("头像图片不见了，清单照样能写", "word/media/creator.png" not in z.namelist() and b"creator" not in z.read("word/document.xml") + z.read("word/header1.xml") and ET.fromstring(z.read("word/header1.xml")) is not None)
        finally:
            X.FACE = face
        used = [x.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id") for x in xml["word/document.xml"].iter(ns + "hyperlink")]
        ok("每个链接都有去处，网址里的怪字符转了码", len(used) == 8 and "https://c.org/s" in ids.values() and all(x in ids for x in used) and "https://a.org/a%20b?x=1&y=%3C2%3E" in ids.values() and "https://doi.org/10.1002/(sici)1%3C1::aid-x%3E3.0.co;2-%23" in ids.values() and X.link("https://a.org/50%") == "https://a.org/50%25")
        S["half"] = True
        os.remove(q)
        rm_, d = os.remove, os.path.join(base, "某人的论文下载清单(必看)（新）.docx")
        rm_(f)
        os.makedirs(f)                                  # 假装原来那份正被 Word 开着，写不进去
        R.tables(S, base)
        ok("原来那份正开着：另存一份，并照实说是哪一份", S["doc"] == os.path.basename(d) and zipfile.is_zipfile(d) and f"「{S['doc']}」" in R.message(S, base) and "有 1 篇论文的附件" in R.message(S, base))
        os.rmdir(f)
        R.tables(S, base)
        ok("能写了就写回原来的名字，不留两份", S["doc"] == doc and not os.path.exists(d) and zipfile.is_zipfile(f) and not [x for x in os.listdir(base) if x.endswith(".tmp")])
    finally:
        shutil.rmtree(base, ignore_errors=True)


def manual():
    """用户自己手动下好的 PDF：认出是哪一篇，复制过去，原来的不动；只有摘要的不收；文件夹里很早以前的文件不看。"""
    import shutil, time, rank, run
    rank.T.update(zones=True)
    base, dl, said = tempfile.mkdtemp(), tempfile.mkdtemp(), []
    say, run.say = run.say, said.append
    try:
        T = ["A test of protein folding in small cells under pressure", "Rivers and lakes of the northern plains in winter", "Slow growth of copper crystals in quiet water"]
        P = [dict(n=i, title=t, doi=f"10.1000/m.{i}", journal="J", issn=[], date="2020-05-06", year=2020, is_pre=False, pre=[], status="确认", why="", role=["第一作者"], maybe=False, me=0, nauth=2, ncorr=1, tier=1, authors=["Li Wang", "Bo Chen"],
                  pages=0, use=True, need=True, ver=None, hand=dict(ver="正式版", url="https://a.org/1", by="x")) for i, t in enumerate(T, 1)]
        S = dict(layout=2, when=time.strftime("%Y-%m-%d %H:%M"), who=dict(kind="person", zh="", en=["Li Wang"], name="某人", mails=[]), opt=dict(role="all", tier=4, data=False), papers=P, other=[], miss=[])
        page = lambda i: f"{T[i - 1]}\nLi Wang, Bo Chen\nhttps://doi.org/10.1000/m.{i}\n" + FILL
        f = [os.path.join(dl, x) for x in ("1.pdf", "2.pdf", "3.pdf")]
        pdf(f[0], [page(1), FILL, FILL + REFS])
        pdf(f[1], [page(2)])
        pdf(f[2], [page(3), FILL, FILL + REFS])
        os.utime(f[2], (time.time() - 9 * 86400,) * 2)
        J = run.Job(base, S, None)
        run.loose(J, S, [dl])
        ok(f"手动下好的：认出来、放进对应的文件夹 {P[0].get('file')}", P[0]["ver"] == "正式版" and os.path.isfile(P[0]["file"]) and P[0]["file"].startswith(os.path.join(base, "Top5%（1区）", f"2020-05-06_J_{T[0][:9]}")) and os.path.basename(P[0]["file"]).startswith(f"2020-05-06_{T[0][:9]}") and not P[0]["need"] and P[0]["hand"] is None)
        ok("只有摘要的不收，很早以前的文件不看", not P[1].get("file") and not P[2].get("file"))
        ok("用户原来的文件不动", all(os.path.isfile(x) for x in f))
        run.loose(J, S, [f[2]])
        ok("直接给文件的，不管日期", P[2]["ver"] == "正式版")
        J.sweep()
        ok("用完了，系统临时文件夹里不留东西", not os.path.exists(J.stage))
    finally:
        run.say = say
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(dl, ignore_errors=True)


def system():
    """自动更新的核对规则、后台进度、补充文件顺序。"""
    import data, update as U
    from common import alive, brief, progress_line
    ok("版本号比较", U.newer("2.1", "2.0") and U.newer("2.0.1", "2.0") and not U.newer("2.0", "2.0.0") and not U.newer("1.9", "2.0"))
    ok("换行不影响校验码", U.digest("a.py", b"x\r\ny\n") == U.digest("a.py", b"x\ny\n") and U.digest("a.png", b"x\r\n") != U.digest("a.png", b"x\n"))
    ok("更新包里的路径不能跑到外面", U.safe("tools/run.py") and not U.safe("../x.py") and not U.safe("/etc/x") and not U.safe("C:/x") and not U.safe(".git/config"))
    import json
    good = {"tools/a.py": b"x = 1\n"}
    man = json.dumps({"version": "9.9", "files": {"tools/a.py": U.digest("tools/a.py", good["tools/a.py"])}}).encode()
    ok("校验码对得上才收", U.verify(dict(good, **{"version.json": man}).get)[0]["version"] == "9.9")
    for name, files in (("被改过的文件", {"tools/a.py": b"x = 2\n"}), ("缺文件", {}), ("语法错误", {"tools/a.py": b"x = (\n"})):
        try:
            bad = json.dumps({"version": "9.9", "files": {"tools/a.py": U.digest("tools/a.py", files.get("tools/a.py", good["tools/a.py"])) if name == "语法错误" else U.digest("tools/a.py", good["tools/a.py"])}}).encode()
            U.verify(dict(files, **{"version.json": bad}).get)
            ok("更新包：" + name + " 应该拒收", False)
        except U.Mismatch:
            pass
    ok("进程在不在", alive(os.getpid()) and not alive(0) and not alive(None))
    line = progress_line(dict(state="运行", mode="go", t0=0, total=30, k=4, got=2, title="某篇论文"), now=120)
    ok("不是在下某一篇的时候，说正在做什么，不套括号", progress_line(dict(state="运行", mode="go", t0=0, total=30, k=4, got=2, title="（正在核验有没有撤稿和更正）"), now=120).endswith("正在处理：正在核验有没有撤稿和更正") and progress_line(dict(state="运行", mode="go", t0=0, total=3, k=1, got=0, title="某篇（第 2 轮重试）"), now=120).endswith("某篇（第 2 轮重试）"))
    ok("进度的说法 " + line, line == "正在下载 第4篇，已经下载2篇，总共30篇，用时2分钟。正在处理：某篇论文")
    ok("进度里的题目按宽度截短，一个汉字算两个", brief("中" * 70, 70) == "中" * 35 + "…" and brief("a" * 70, 70) == "a" * 70 and brief("a" * 71, 70) == "a" * 70 + "…")
    ok("数据集文件多、网站又慢的，说清正在收什么", progress_line(dict(state="运行", mode="go", t0=0, total=30, k=4, got=2, title="某篇论文", busy="GEO GSE1，第 31 个文件"), now=120).endswith("正在处理：某篇论文（正在收 GEO GSE1，第 31 个文件）"))
    ok("轻的补充文件先下", sorted(["a.mp4", "b.zip", "c.xlsx", "d.py"], key=data.weight) == ["c.xlsx", "d.py", "b.zip", "a.mp4"])


def renew():
    """自动更新和安装：不联网，用编造的入口和临时文件夹，把每一步走一遍。"""
    import contextlib, io, json, shutil, update as U
    I, d = U.I, tempfile.mkdtemp()
    old = {k: getattr(I, k) for k in ("fetch", "KEEP", "RAW", "ZIPS", "API", "PYPI", "spots", "HERE")}, {k: getattr(U, k) for k in ("ROOT", "CACHE", "STAMP", "DOING", "READY", "LOCK", "SWAP", "VERSION", "spawn")}
    sleep, web, asked = U.time.sleep, {}, []
    man = lambda v, F: json.dumps({"version": v, "files": {p: I.digest(p, b) for p, b in F.items()}}).encode()

    def fetch(url, sec, limit=0, slow=0):
        asked.append(url)
        x = web.get(url, (0, None))
        return x.pop(0) if isinstance(x, list) and len(x) > 1 else x[0] if isinstance(x, list) else x
    try:
        I.fetch, I.KEEP, I.RAW, I.ZIPS, I.API = fetch, os.path.join(d, "半成品"), ["a://github/", "a://m1/", "a://m2/"], ["a://zip"], "a://github-api"
        F = {"SKILL.md": b"new", "tools/a.py": b"x = 2\n", "tools/b.py": b"y = 1\n"}
        web.update({"a://m2/version.json": (200, man("8.1", F)), "a://m1/version.json": (200, man("8.0", {"SKILL.md": b"old"})), "a://github-api": (403, None)})
        v, raw, up = I.newest(2, .1)
        ok(f"几个入口一起问，用版本号最大的，只记下答得对的入口 {v and v['version']} {up}", v["version"] == "8.1" and up == ["a://m2/"] and raw == man("8.1", F))
        web.update({"a://m1/version.json": (200, b"<html>"), "a://m2/version.json": (200, man("9", {"../x.py": b""}))})
        ok("网页、路径往外跑的清单都不认；连不上是 None", I.newest(.3)[0] is None)
        web["a://github/version.json"] = (404, None)
        ok("仓库里没有清单是 {}", I.newest(.3)[0] == {})
        # 第一轮只拿到一个文件，镜像上另一个还是旧的；第二轮齐了
        web.update({"a://github/version.json": (0, None), "a://m2/version.json": (0, None), "a://m1/version.json": (200, man("8.1", F)), "a://m1/SKILL.md": (200, b"new"), "a://m2/tools/a.py": [(200, b"x = 1\n"), (200, b"x = 2\n")]})
        U.time.sleep = lambda s: sleep(min(s, .02))
        del asked[:]
        said = []
        m, G = I.patient(lambda m: True, lambda p: {"tools/b.py": b"y = 1\r\n"}.get(p), U.time.time() + 60, lambda v, n, k: said.append((v, n, k)))
        ok(f"对不上的不收，歇一会儿再试；下到过的不重下，本机一样的不下 {said[-1:]}", m and G.get("tools/a.py") == b"x = 2\n" and asked.count("a://m1/SKILL.md") == 1 and not any(u.endswith("b.py") for u in asked) and said[-1] == ("8.1", 3, 3))
        ok("不要的版本不下载；到点没成说得出原因", I.patient(lambda m: False, lambda p: None, U.time.time() + 9) == (m, {}) and (web.update({"a://m2/tools/a.py": (200, b"x = 1\n")}), shutil.rmtree(I.KEEP), I.patient(lambda m: True, lambda p: None, U.time.time() + 1))[2] == (None, "作者还没把新版本传完整，或者镜像还没刷新"))

        # 换上：备份、替换、去掉没用的旧文件；中途写不进去就全部退回
        U.ROOT, U.CACHE, U.VERSION = os.path.join(d, "tool"), os.path.join(d, "更新"), "8.0"
        U.STAMP, U.DOING, U.READY, U.LOCK, U.SWAP = (os.path.join(U.CACHE, x) for x in ("a.json", "b.json", "待装", "c.lock", "d.lock"))
        A = {"SKILL.md": b"old", "tools/a.py": b"x = 1\n", "tools/gone.py": b"z = 1\n"}
        for p, b in {**A, "version.json": man("8.0", A), "用户的.txt": b"mine"}.items():
            I.put(os.path.join(U.ROOT, *p.split("/")), b)
        now = lambda: {os.path.relpath(os.path.join(r, f), U.ROOT).replace(os.sep, "/"): open(os.path.join(r, f), "rb").read() for r, _, fs in os.walk(U.ROOT) for f in fs}
        was, real, k = now(), os.replace, []

        def broken(a, b):
            k.append(b)
            if len(k) == 3:
                raise PermissionError
            real(a, b)
        os.replace = broken
        try:
            why = U.swap({**G, "version.json": man("8.1", F)})
        finally:
            os.replace = real
        ok(f"换到一半写不进去：全部退回，一个字节都不差 {why}", "写不进去" in why and now() == was)
        for p, b in {**G, "version.json": man("8.1", F), ".ok": b"ok"}.items():
            I.put(os.path.join(U.READY, "8.1", *p.split("/")), b)
        ok("备好的认得出；换上以后和新版一样，旧文件去掉了，用户自己的东西还在", U.ready() == "8.1" and U.apply("8.1") == "" and now() == {**{p: G[p] for p in F}, "version.json": man("8.1", F), "用户的.txt": b"mine"})
        I.put(os.path.join(U.READY, "8.2", "version.json"), man("8.2", F))
        ok("没标记备好的不用；备好以后被动过的不用", U.ready() != "8.2" and (I.put(os.path.join(U.READY, "8.2", ".ok"), b"ok"), U.ready())[1] == "8.2" and "不完整" in U.apply("8.2") and now()["SKILL.md"] == b"new")

        # 多久查一次
        del asked[:]
        U.stamp(checked=U.time.time())
        U.wipe(os.path.join(U.READY, "8.1"))
        flag = os.environ.pop(U.FLAG, None)
        I.spots, U.spawn = lambda: [], lambda *a: asked.append("后台") or 0
        with contextlib.redirect_stdout(io.StringIO()) as out:
            U.ensure(["who"], busy=lambda: False)
            n = len(asked)
            U.stamp(checked=0)
            U.ensure(["who"], busy=lambda: False)
        if flag is not None:
            os.environ[U.FLAG] = flag
        ok("刚查过的不再上网；过了 10 分钟再查，有新版本就起后台去下", n == 0 and "a://m1/version.json" in asked and asked[-1] == "后台" and "8.1" in out.getvalue())

        # 登记过的说明跟着换新
        I.HERE = os.path.join(d, "tool")
        I.put(os.path.join(I.HERE, "SKILL.md"), "工具目录：`<工具目录>`（这份 SKILL.md 所在的文件夹）。下面的命令都以 `python <工具目录>/tools/run.py` 开头，新".encode())
        S = [os.path.join(d, x) for x in ("c1", "c2", "c3", "c4")]
        for s, exe, root in ((S[0], sys.executable, I.HERE), (S[1], "C:/没有这个/python", I.HERE), (S[2], "python", os.path.join(d, "别的"))):
            I.put(os.path.join(s, "SKILL.md"), f"下面的命令都以 `{exe} \"{root}/tools/run.py\"` 开头，旧".replace("\\", "/").encode())
        I.spots = lambda: [("", s) for s in S] + [("", I.HERE)]
        n, T = I.refresh(), [(I.slurp(os.path.join(s, "SKILL.md")) or b"").decode() for s in S]
        ok(f"登记的说明换新：只换指向这个文件夹的，没登记的不添 {n}", n == 2 and T[0].endswith("新") and T[2].endswith("旧") and T[3] == "" and I.refresh() == 0)
        py = sys.executable.replace("\\", "/")
        ok("命令里的 Python 照旧，不在了才换；路径写全", all(py in t and "<工具目录>" not in t and "没有这个" not in t for t in T[:2]))
        own = I.slurp(os.path.join(I.HERE, "SKILL.md"))
        I.register()
        ok("工具就放在技能文件夹里的，登记时不改它自己的 SKILL.md；别处的都写上", I.slurp(os.path.join(I.HERE, "SKILL.md")) == own and all((I.slurp(os.path.join(s, "SKILL.md")) or b"").decode().endswith("新") for s in S))

        # 软件源、已经装好的包
        I.PYPI = ["http://a", "http://b", "http://c"]
        web.update({"http://c/certifi/": (200, b'<a href="../f/c-1.whl#sha256=0">'), "http://c/f/c-1.whl": (200, b"x"), "http://a/certifi/": (200, b"no")})
        ok("装依赖：先用真的下得下来的源", I.indexes()[0] == "http://c")
        I.put(os.path.join(d, "r.txt"), b"requests>=2,<99\n")
        I.put(os.path.join(d, "s.txt"), b"requests>=2\nnot-there>=1\n")
        I.put(os.path.join(d, "t.txt"), b"requests>=99\n")
        ok("已经装好的包不再装；少了、旧了才装", [I.present(os.path.join(d, x)) for x in ("r.txt", "s.txt", "t.txt")] == [True, False, False])
    finally:
        U.time.sleep = sleep
        for m, o in zip((I, U), old):
            for k, v in o.items():
                setattr(m, k, v)
        shutil.rmtree(d, ignore_errors=True)


def people():
    """认人：论文库把一个人拆成几条的并起来，同名的别人分开；只挂过一年名的不算候选人；中文名不同的不算；几乎不花额度。"""
    import types, who as W
    year = __import__("time").localtime().tm_year
    r = lambda i, works=20, orcid="", inst=(("I1", 2010, year),), tid=("T1", "T2"), theme="international trade economics", name="Bin Sheng": dict(id=i, name=name, orcid=orcid, works=works, cited=works * 10, inst={a: [b, c] for a, b, c in inst},
                                                                                                          stay={a: c - b + 1 for a, b, c in inst}, tid=list(tid), theme=[(theme, 5)])
    ids = lambda G: [[x["id"] for x in g] for g in G]
    ok("研究主题有两个相同的并成一位；登记的 ORCID 不同的分开", ids(W.people([r("A1"), r("A2", 3), r("A3", 9, "1", tid=("T8", "T9")), r("A4", 8, "2", tid=("T8",))])[0]) == [["A1", "A2"], ["A3"], ["A4"]])
    ok("单位一个都对不上的，主题相同也不并", not W.one(r("A2", inst=(("I9", 2010, 2020),)), [r("A1")]) and W.one(r("A2", inst=()), [r("A1")]))
    two = lambda a, b: W.one(r("A2", orcid="2", inst=[(f"I{i}", 2010, 2020) for i in a]), [r("A1", orcid="1", inst=[(f"I{i}", 2010, 2020) for i in b])])
    ok("一个人登记了两个 ORCID：单位有三个以上、一半以上相同才并；待过几十上百个单位的要两边都有一半相同", two(range(4), range(5)) and not two(range(1), range(5)) and not two(range(10), range(7, 17)) and not two(range(80), range(50, 170)) and two(range(80), range(10, 120)))
    ok("两个 ORCID 的：最主要的研究主题也要互相对得上", not W.one(r("A2", orcid="2", inst=[(f"I{i}", 2010, 2020) for i in range(4)], tid=("T9", "T1", "T2")), [r("A1", orcid="1", inst=[(f"I{i}", 2010, 2020) for i in range(4)])]))
    G = ids(W.people([r("A1", 50, "1", tid=("T1", "T2", "T3")), r("A2", 40, "2", tid=("T4", "T5", "T1")), r("A3", 3, tid=("T5", "T4", "T1"))])[0])
    ok(f"和两个人都对得上的小记录，归到最像的那一位 {G}", ["A2", "A3"] in G and ["A1"] in G)
    cas = [("I19820366", 2010, 2020), ("I4210165038", 2010, 2020), ("I1", 2010, 2020)]
    ok("两个 ORCID 的：中科院、国科大这种大单位不算共同单位", not W.one(r("A2", orcid="2", inst=cas), [r("A1", orcid="1", inst=cas)]) and W.one(r("A2", orcid="2", inst=cas + [("I2", 2010, 2020), ("I3", 2010, 2020)]), [r("A1", orcid="1", inst=cas + [("I2", 2010, 2020), ("I3", 2010, 2020)])]))
    G, note, odd = W.people([r("A1"), r("A2", 90, inst=(("I2", 2000, year), ("I1", 2015, 2015)), tid=("T5", "T6")), r("A3", 1, tid=("T7",))], {"I1"})
    ok(f"只在那里挂过一年名的、只有一两篇的，不算候选人 {ids(G)}", ids(G) == [["A1"]] and note and not odd)
    G, note, odd = W.people([r("A1"), r("A2", 60, tid=("T5", "T6"), theme="oncology medicine")], {"I1"}, 0, ["economics"])
    ok("说了研究方向：方向对不上的不算候选人", ids(G) == [["A1"]] and not odd)
    ok("没有一位方向对得上的，要说出来", W.people([r("A2", theme="oncology medicine")], {"I1"}, 0, ["economics"])[2] is True)
    fit = lambda theme, said: W.fit([r("A1", theme=theme)], W.direction(said)[0]) > 0
    ok("学院、专业的说法和研究主题对得上", all(fit(a, b) for a, b in (("ion channels molecular biology biochemistry, genetics and molecular biology", "life sciences"), ("plant ecology plant science agricultural and biological sciences", "biology"), ("banking finance economics, econometrics and finance", "Economics"),
                                                               ("banking finance economics, econometrics and finance", "financial engineering"), ("image retrieval computer vision computer science", "School of Computer Science"), ("contract law law social sciences", "law"))))
    ok("不沾边的对不上", not any(fit(a, b) for a, b in (("quality of life health economics", "life sciences"), ("lung cancer oncology medicine", "economics"), ("claw injuries veterinary", "law"), ("neural networks artificial intelligence computer science", "art"))))
    ok("都像的留着，请用户选", len(W.people([r("A1", 50), r("A2", 40, tid=("T5", "T6"))], {"I1"})[0]) == 2)
    ok("ORCID 里登记的是别的中文名，就不是他；繁体字的没法比，不算", W.not_him(["张帷"], "张伟") and not W.not_him(["张伟"], "张伟") and not W.not_him(["張偉"], "张伟") and not W.not_him([], "张伟"))
    s = W.spell("Yigong Shi")
    ok(f"英文署名的几种写法 {s}", s[0] == "Yigong Shi" and {"Shi Yigong", "Yi-Gong Shi"} <= set(s) and W.spell("John Smith") == ["John Smith"])

    asked = []

    def net(hit, total=None):                           # 假的论文库：联想查询给 hit 条同名的，按编号取得到每一条
        def js(url, params=None, **k):
            asked.append(url)
            if "/autocomplete/" in url:
                return {"results": [dict(id=f"x/A{i}", display_name="Bin Sheng") for i in range(hit)], "meta": {"count": total or hit}}
            a = lambda i: {"id": "x/" + i, "display_name": "Bin Sheng", "orcid": None, "works_count": 5, "cited_by_count": 9, "affiliations": [], "topics": []}
            return a(url.rsplit("/", 1)[-1]) if "/authors/" in url else {"results": [a(f"A{i}") for i in range(30)], "meta": {"count": 130}}
        return types.SimpleNamespace(json=js, broke="", busy="", down={})
    me, paid = W.Name("", ["Bin Sheng"]), lambda: [u for u in asked if u == W.OA + "authors"]
    rows, more = W.find(net(4), me, ["Bin Sheng"], {"I1"})
    ok("同名的不多时，只用不花额度的查询", len(rows) == 4 and more == 0 and not paid())
    rows, more = W.find(net(10, 40), me, ["Bin Sheng"], {"I1"})
    ok("同名的超过 10 位，才按条件查，并说出还有几位没看", len(rows) == 30 and more == 30 and len(paid()) == 1)
    ok("不许花额度时不花", W.find(net(10, 40), me, ["Bin Sheng"], pay=False)[1] == 30 and len(paid()) == 1)
    W.find(net(10, 40), me, ["Bin Sheng", "Sheng Bin"], {"I1"})
    ok("名字的几种写法合成一次查，只花一次的额度", len(paid()) == 2)
    flt = []
    W.tops(types.SimpleNamespace(json=lambda url, params=None, **k: flt.append(params["filter"]) or {"results": []}), ["A1", "A2"], ["T1", "T2"])
    ok("代表论文只从主要的研究主题里挑", flt and flt[0].startswith("author.id:A1|A2,topics.id:T1|T2,"))
    ok("看得出最近是不是还在所给的机构", W.lately([r("A1")], {"I1"}) and not W.lately([r("A1", inst=(("I1", 2000, 2010),))], {"I1"}) and not W.lately([r("A1")], ()))


def quota():
    """OpenAlex 的额度用完了：花额度的不再问，不花额度的照常；一时太忙和额度用完要分开说。"""
    import types
    from common import Net
    net, sent = Net(cache=False), []
    say = lambda code, left=None, js=None: types.SimpleNamespace(status_code=code, ok=code == 200, url="https://api.openalex.org/works", headers=dict({"X-RateLimit-Reset": "3700"}, **({"X-RateLimit-Remaining": left} if left is not None else {})), json=lambda: js or {"n": 1})
    back = [say(429)]
    net.request = lambda url, **k: sent.append(url) or back[0]
    A = "https://api.openalex.org/"
    ok("一时太忙不算额度用完", net.json(A + "works", {}) is None and not net.broke and "太忙" in net.trouble())
    back[0] = say(429, "0")
    ok("额度用完了要说什么时候恢复", net.json(A + "works", {}) is None and "额度用完了，约 1 小时 1 分后恢复" in net.trouble())
    back[0], n = say(200, "0"), len(sent)
    ok("用完以后：花额度的不再问", net.json(A + "works", {}) is None and net.json(A + "authors", {}) is None and len(sent) == n)
    ok("用完以后：不花额度的照常", net.json(A + "authors/A1", {}) and net.json(A + "autocomplete/authors", {"q": "x"}) and net.json(A + "works/doi:10.1/x", {}) and len(sent) == n + 3)


def mates():
    """重名多的人：按「同名 + 老合作者」再搜一遍。查询每次都一样（才用得上缓存），没查成要说出来。"""
    import works
    A = lambda i, n, u=None: dict(author=dict(id=f"https://openalex.org/{i}", display_name=n), raw_author_name=n, institutions=[dict(id="https://openalex.org/" + u, display_name="U")] if u else [])
    W = {f"W{k}": dict(id=f"W{k}", title=f"Testing paper number {k}", doi=None, publication_year=2015, referenced_works=[], primary_topic=dict(subfield=dict(id="S"), domain=dict(id="D")),
                       authorships=[A("A1", "Wei Zhang", "I1")] + [A(f"A{100 + (j * 37 + k) % 90}", "Li Na") for j in range(30)]) for k in range(8)}
    who = dict(zh="张伟", en=["Wei Zhang"], ids=["A1"], rare=[], orcid="", orcids=[], orcid_dois=[], home=["I1"], span={"I1": (2010, 2020)}, mails=[])
    asked, miss, pull = [], [], works.pull
    try:
        for order in (sorted(W), sorted(W, reverse=True)):
            works.pull = lambda net, flt, *a: (asked.append(flt), ([], False))[1]
            works.attribute(None, dict(who), works.Name("张伟", ["Wei Zhang"]), {k: W[k] for k in order}, {}, "", lambda s: None, miss)
    finally:
        works.pull = pull
    ok("合作者有并列的，每次运行查的也是同一批人", len(asked) == 2 and asked[0] == asked[1] and asked[0].count("|") == 59)
    ok(f"按老合作者没查成，要记下来 {miss}", len(miss) == 2)


def crowd():
    """按机构列目录：一页一页取全，别的大学的同名学院不算；上百人署名的论文，排在后面的人和机构不能漏。"""
    import types, org, report as R, works
    U = "School of Economics"

    def one(name, *aff, id=None):                       # 一位作者。aff：(机构编号, 单位原文)，几个单位写几条
        return dict(author=dict(id=id or "x/A-" + name, display_name=name), raw_author_name=name, institutions=[dict(id="x/" + i, lineage=["x/" + i], display_name=i) for i, _ in aff],
                    raw_affiliation_strings=[s for _, s in aff], affiliations=[dict(raw_affiliation_string=s, institution_ids=["x/" + i]) for i, s in aff])
    w = lambda k, *A: dict(id=f"x/W{k}", doi=None, title=f"Growth and trade in region number {k}", publication_year=2024, publication_date="2024-01-01", type="article", authorships=list(A), locations=[], referenced_works_count=9)
    herd = [one(f"P{i}", ("I9", "Institute")) for i in range(100)]
    L = [w(1, one("甲", ("I1", U + ", Nankai University"))), w(2, one("乙", ("I1", "Business School, Nankai University")), one("丙", ("I2", U + ", Fudan University"))),
         w(3, one("丁", ("I1", "Business School, Nankai University"), ("I2", U + ", Fudan University"))), w(4, *herd)] + [w(k, one("戊", ("I1", U))) for k in range(5, 216)]
    asked = []

    def js(url, params=None, **k):
        asked.append((url, params))
        if url.endswith("/W4"):
            return dict(id="x/W4", authorships=herd + [one(f"Q{i}", ("I9", "Institute")) for i in range(50)] + [one("己", ("I1", U))])
        p = params.get("page", 1)
        return dict(results=json.loads(json.dumps(L[(p - 1) * 200:p * 200])), meta=dict(count=len(L), next_cursor="n"))
    import json
    net, T = types.SimpleNamespace(json=js, trouble=lambda: "x"), dict(id="I1", name="Nankai University", unit=U)
    P, miss = org.gather(net, T, lambda s: None)[1::2]
    got = {p["title"].rsplit(" ", 1)[-1] for p in P}
    ok(f"机构的目录一页一页取全，不用 cursor（没有密钥的不让用） {len(P)}", len(P) == 213 and not miss and [p.get("page") for _, p in asked[:2]] == [1, 2] and not any("cursor" in p for _, p in asked))
    ok("限定了学院：别的大学的同名学院不算", "1" in got and not got & {"2", "3"})
    ok("限定了学院：上百人署名的取全名单再看", any(p["title"].endswith(" 4") and p["me"] == 150 and p["nauth"] == 151 and not p["many"] for p in P))
    x = dict(w(1, one("甲", ("I1", U))), publication_year=1900, publication_date="1900-01-01")
    x = works.merge({x["id"]: x}, {x["id"]: (0, "确认", "x")}, {}, False, None)[0][0]
    ok("论文库不知道年份时填的 1900，不当成真的年份", x["year"] is None and x["date"] == "")
    P = org.gather(net, dict(T, unit=""), lambda s: None)[1]
    p = next(p for p in P if p["title"].endswith(" 4"))
    ok("不限学院：上百人署名的也不漏，不当成通讯作者单位", len(P) == 215 and p["many"] and not p["role"])
    who = dict(zh="", en=["Li Gao"], ids=["A1"], rare=[], orcid="", orcids=[], orcid_dois=[], pages=[], home=[], span={}, mails=[])
    keep = works.pull
    try:
        works.pull = lambda net, flt, *a: ([w(1, *herd), w(2, one("Li Gao", id="x/A1"))], True)
        me, W = works.gather(net, who, lambda s: None)[:2]
    finally:
        works.pull = keep
    i = works.mine(W["x/W1"], who, me)
    ok("上百人署名、本人排在 100 名以后的，不当成「作者名单里没有这个人」", i == 100 and works.mine(W["x/W2"], who, me) == 0 and works.role(W["x/W1"], i) == ([], False))
    ok("署名位置的说法", (R.place(dict(me=2, nauth=5)), R.place(dict(me=2, nauth=100, many=True), "作者"), R.place(dict(me=100, nauth=101, many=True))) == ("第 3 位，共 5 位", "第 3 位，共 100 位以上作者", "排在第 100 位以后"))


def twin():
    """预印本和正式发表的是同一篇：题目改过的，按 arXiv 编号和 arXiv 登记的 DOI 合并；论文库没标成公开、网址本身就是 PDF 的，也去试。"""
    import types, works
    A = [dict(author=dict(id="x/A1", display_name="Li Wang"), raw_author_name="Li Wang", institutions=[])]

    def w(k, title, doi="", kind="article", src="Test Journal", year=2020, **loc):
        l = dict(dict(landing_page_url="https://doi.org/" + doi if doi else "", pdf_url=None, is_oa=False, version="", license=None), **loc)
        return dict(id=f"x/W{k}", doi="https://doi.org/" + doi if doi else None, title=title, type=kind, publication_year=year, publication_date=f"{year}-01-01", authorships=A, primary_location=dict(source=dict(display_name=src)), locations=[l] if l["landing_page_url"] else [], referenced_works_count=9)
    ar = lambda i: dict(landing_page_url="http://arxiv.org/abs/" + i, pdf_url="https://arxiv.org/pdf/" + i, is_oa=True, version="submittedVersion")
    L = [w(1, "Networks learning the transition", "10.1000/a"), w(2, "Continuous networks for many body systems", kind="preprint", src="arXiv", **ar("2005.04857")), w(3, "Recognizing the phase by machines", kind="preprint", src="arXiv", landing_page_url="https://arxiv.org/pdf/2005.04857"),
         w(4, "Pairing in asymmetric matter", "10.1000/b", **ar("nucl-th/0609065")), w(5, "Phase diagram of a condensate", kind="preprint", src="arXiv", year=2006, **ar("nucl-th/0609065v2")), w(6, "Rivers and lakes of the north", kind="preprint", src="arXiv", **ar("2101.00001")),
         w(7, "A talk about birds", "10.1000/c", **ar("2202.00002")), w(8, "A paper about fishes", "10.1000/d", **ar("2202.00002"))]
    feed = "<feed><entry><id>http://arxiv.org/abs/2005.04857v3</id><title>x</title><arxiv:doi xmlns:arxiv='x'>10.1000/A</arxiv:doi></entry><entry><id>http://arxiv.org/abs/2101.00001v1</id></entry></feed>"
    asked = []
    net = types.SimpleNamespace(text=lambda url, q, **k: asked.append(q["id_list"]) or (feed, url))
    got = works.twins(net, L)
    ok(f"arXiv 登记的正式发表 DOI：成批问一次 {asked}", got == {"10.1000/a"} and len(asked) == 1 and L[1]["twin"] == L[2]["twin"] == "10.1000/a" and "twin" not in L[5])
    P = works.merge({x["id"]: x for x in L}, {x["id"]: (0, "确认", "x") for x in L}, {}, False, None)[0]
    P = {p["title"]: p for p in P}
    ok(f"改过题目的预印本并进正式发表的那一篇 {sorted(P)}", sorted(P) == ["A paper about fishes", "A talk about birds", "Networks learning the transition", "Pairing in asymmetric matter", "Rivers and lakes of the north"])
    ok("合并以后：旧题目和预印本的地址都留着", len(P["Networks learning the transition"]["alt"]) == 2 and "https://arxiv.org/pdf/2005.04857" in [l["pdf"] for l in P["Networks learning the transition"]["locs"]])
    # 题目改过、没有 arXiv 编号的：先看 Crossref 登记的正式版；没有登记的才比题目、作者、日期，同一团队的另一篇论文不许并进来
    def z(k, title, names, day, doi="", kind="article", **x):
        return dict(id=f"x/W{k}", doi="https://doi.org/" + doi if doi else None, title=title, type=kind, publication_year=int(day[:4]), publication_date=day, authorships=[dict(author=dict(id=None, display_name=n), raw_author_name=n, institutions=[]) for n in names.split(", ")], primary_location=dict(source=dict(display_name="bioRxiv" if kind == "preprint" else f"Journal {k}")), locations=[], referenced_works_count=9, **x)
    AF, NA = "Richard Evans, John Jumper, Demis Hassabis", "Hu Li, Tao Wu, Nan Yan"
    M = [z(1, "Highly accurate protein structure prediction with AlphaFold", "John Jumper, Richard Evans, Demis Hassabis", "2021-07-15", "10.1000/af"), z(2, "Protein complex prediction with AlphaFold-Multimer", AF, "2021-10-04", "10.1101/2021.10.04.463034", "preprint"),
         z(3, "Molecular basis for pore blockade of human sodium channel Nav1.2 by the conotoxin", NA, "2020-03-22", "10.1000/12"), z(4, "Structural basis for pore blockade of the human cardiac sodium channel Nav1.5 by the drug quinidine", "Li Hu, T. Wu, Yan Nan", "2021-02-01", "10.1000/15"),
         z(5, "Structural basis for pore blockade of the human cardiac sodium channel Nav1.5 by tetrodotoxin and quinidine", NA, "2019-12-30", "10.1101/2019.12.30.890681", "preprint"), z(6, "Structural basis for pore blockade of the human cardiac sodium channel by many drugs", NA, "2021-01-01", "10.1000/99"),
         z(7, "Ketamine changes outcome valuation in a pennies task", "Ann Lee, Bo Xu, Cy Fox", "2021-01-01", "10.1101/2021.01.01.111111", "preprint"), z(8, "Therapeutic doses attenuate the aversive effect of losses", "Ann Lee, Bo Xu, Cy Fox", "2022-01-01", "10.1000/ket"),
         z(9, "A long story of small rivers in the north", "Ann Lee, Bo Xu, Cy Fox", "2021-05-01", "10.1101/2021.05.01.222222", "preprint"), z(10, "A long story of small rivers in the far north", "Ann Lee, Bo Xu, Cy Fox", "2022-05-01", "10.1000/riv"),
         z(11, "Green tea leaves in the warm south", "Ann Lee, Bo Xu, Cy Fox", "2021-05-01", "10.1101/2021.05.01.333333", "preprint"), z(12, "Green tea leaves in the warm south", "Ann Lee, Bo Xu, Cy Fox", "2022-05-01", "10.1000/tea"),
         z(13, "Counting birds over the quiet lakes", "Ann Lee, Bo Xu, Cy Fox", "2023-05-01", "10.1101/2023.05.01.444444", "preprint"), z(14, "Counting birds over the quiet winter lakes", "Ann Lee, Bo Xu, Di Hao", "2023-08-01", "10.1000/bird")]
    asked, REL = [], {"10.1101/2021.01.01.111111": "10.1000/KET", "10.1101/2021.05.01.222222": "10.1000/other"}
    net = types.SimpleNamespace(text=lambda *a, **k: ("", ""), json=lambda url, q=None, *a, **k: asked.append(q["filter"]) or {"message": {"items": [{"DOI": d[4:].upper(), "relation": {"is-preprint-of": [{"id-type": "doi", "id": REL[d[4:]]}]} if d[4:] in REL else {}} for d in q["filter"].split(",")]}})
    got = works.twins(net, M)
    ok(f"Crossref 登记的正式版：成批问一次，题目和正式版一样的不问 {asked}", got == {"10.1000/ket", "10.1000/other"} and len(asked) == 1 and "333333" not in asked[0] and "463034" in asked[0])
    joined = lambda L, **k: {works.tail(p["oa"]): sorted(works.tail(x) for x in p["pdf_all"]) for p in works.merge({x["id"]: x for x in L}, {x["id"]: (0, "确认", "x") for x in L}, {}, False, None, **k)[0]}
    J = joined(M[:3] + [M[5], M[3], M[4]] + M[6:])
    ok(f"同一团队的两篇论文，题目再像也不并 {J}", J["W1"] == ["W1"] and J["W2"] == ["W2"] and J["W3"] == ["W3"])
    ok("题目改过的预印本：并进最像的那一篇，不是碰上的第一篇；姓名前后颠倒、缩写的也认得", J["W4"] == ["W4", "W5"] and J["W6"] == ["W6"])
    ok("登记了正式版的：题目全改了也并得上；登记的是别的论文，就不再按题目猜", J["W8"] == ["W7", "W8"] and J["W10"] == ["W10"] and J["W9"] == ["W9"])
    ok("最后一位作者不同的，不并", J["W13"] == ["W13"] and J["W14"] == ["W14"])
    t, day = "Structural basis for pore blockade of the human sodium channel Nav1.5 by quinidine", "2020-01-01"
    for word, x, want in (("只多一个词", z(21, t + " alone", NA, "2021-01-01"), True), ("编号不一样", z(21, t.replace("1.5", "1.2"), NA, "2021-01-01"), False), ("预印本反而在后面", z(21, t + " alone", NA, "2019-06-01"), False), ("隔了 5 年", z(21, t + " alone", NA, "2025-01-01"), False),
                          ("只有一位作者相同", z(21, t + " alone", "Bo Xu, Cy Fox, Nan Yan", "2021-01-01"), False), ("最后一位作者不同", z(21, t + " alone", "Tao Wu, Nan Yan, Hu Li", "2021-01-01"), False), ("只有六成词一样", z(21, "Structural basis for pore blockade of many other things by toxin Nav1.5", NA, "2021-01-01"), False)):
        ok(f"预印本和正式版是不是同一篇：{word}", bool(works.same(z(20, t, NA, day, kind="preprint"), x)) is want)
    J = joined([z(20, t, NA, day, kind="preprint"), z(21, "Structural basis for the slow opening of the human sodium channel Nav1.5", NA, "2021-01-01")] + [z(30 + i, f"Structural basis for the {a} of the human sodium channel Nav1.{i}", NA, "2020-06-01") for i, a in enumerate(("fast closing", "warm sensing", "cold sensing", "heavy load", "long sleep", "light touch"))])
    ok(f"同一团队常用的套话分量轻：光是「某某的结构基础」一样，不算同一篇 {J['W21']}", J["W21"] == ["W21"] and len(J) == 8)
    J = joined([dict(x) for x in M[3:6]], apart=lambda w: "")
    ok(f"用户点名要的论文：题目不一样就不并 {J}", J == {"W4": ["W4"], "W5": ["W5"], "W6": ["W6"]})
    u = "https://qks.sufe.edu.cn/J/PDFFull/A1.pdf"
    ok("网页地址本身就是 PDF 的也去试；ADS 网址里的 arXiv 编号认得出", [(l["pdf"], bool(l["oa"]), l["more"]) for l in works.places(w(9, "x", landing_page_url=u))] == [(u, False, True)] and not works.places(w(9, "x", landing_page_url="https://example.org/abs/1"))
       and works.places(w(9, "x", landing_page_url="https://ui.adsabs.harvard.edu/abs/2020arXiv200504857W/abstract"))[0]["pdf"] == "https://arxiv.org/pdf/2005.04857")
    import fetch as F
    x = w(9, "A long enough title about small rivers", landing_page_url=u)
    net = types.SimpleNamespace(quota=None, json=lambda url, *a, **k: dict(results=[x]) if "openalex" in url else None)
    L = [F.elsewhere(net, paper(title=t, authors=["Li Wang"], pdf_all={}), {}) for t in (x["title"], "Another long title about big mountains")]
    ok(f"按题目找到的其它版本：网址本身就是 PDF 的也试，题目不一样的不要 {L}", [[l["pdf"] for l in y] for y in L] == [[u], []])


def meets():
    """会议论文：论文库、出版社各有各的写法，都要认得是哪个会；附属论文集不算主会；NeurIPS 这些不编 DOI 的，不能当成预印本。"""
    import shutil, types, cite, fetch as F, naming as N, pdfcheck as C, rank, works
    was = dict(rank.T)
    rank.T.clear()
    rank.T.update(issn={}, name={}, ccf={}, jif={}, src=["表"], zones=True, conf=[[flat(a), b, k, "表"] for a, b, k in (
        ("IEEE/CVF Conference on Computer Vision and Pattern Recognition", "CVPR", 1), ("International Conference on Computer Vision", "ICCV", 1), ("Annual Meeting of the Association for Computational Linguistics", "ACL", 1), ("ACM Conference on Human Factors in Computing Systems", "CHI", 1),
        ("North American Chapter of the Association for Computational Linguistics", "NAACL", 2), ("International Conference for High Performance Computing, Networking, Storage, and Analysis", "SC", 1), ("International Conference on Supercomputing", "ICS", 2), ("AAAI Conference on Artificial Intelligence", "AAAI", 1),
        ("Spoken Language Technology", "SLT", 3), ("European Conference on Computer Vision", "ECCV", 2), ("International Cryptology Conference", "CRYPTO", 1), ("ACM SIGCOMM Conference", "SIGCOMM", 1), ("Theory of Cryptography Conference", "TCC", 2), ("International Conference on Machine Learning", "ICML", 1),
        ("International Symposium on Theory, Algorithmic Foundations, and Protocol Design for Mobile Networks and Mobile Computing", "MobiHoc", 2), ("International Colloquium on Automata, Languages and Programming", "ICALP", 2), ("International World Wide Web Conference", "WWW", 1), ("Conference on Neural Information Processing Systems", "NeurIPS", 1))])
    at = lambda j, b="", **k: rank.of(dict(journal=j, book=b, issn=[], is_pre=False, **k))[0]
    long = "IEEE Computer Society Conference on Computer Vision and Pattern Recognition"
    got = [at(*x) for x in ((f"{long}/Proceedings - {long}/Proceedings",), ("Conference of the North American Chapter of the Association for Computational Linguistics: Human Language Technologies (NAACL-HLT)",), ("National Conference on Artificial Intelligence",), ("ACM/IEEE Conference on Supercomputing (SC)",),
                            ("Proceedings of the 19th International Conference on Supercomputing",), ("IEEE Spoken Language Technology Workshop (SLT)",), ("ACM International Symposium on Mobile Ad Hoc Networking and Computing (MobiHoc)",), ("Proceedings of Machine Learning Research", "Proceedings of the 36th International Conference on Machine Learning"))]
    ok(f"会议的各种写法都对得上名录 {got}", got == [1, 2, 1, 1, 2, 3, 2, 1])
    got = [at(*x) for x in (("Findings of the Association for Computational Linguistics: ACL (Findings of ACL)",), ("CHI Conference Extended Abstracts on Human Factors in Computing Systems (CHI EA)",), ("International World Wide Web Conference (WWW)", "Companion Proceedings of the The Web Conference 2018"),
                            ("IEEE International Conference on Computer Vision Workshops",), ("ICML Workshop on Machine Learning",), ("ACM SIGCOMM Internet Measurement Conference",), ("Elsevier eBooks", "Machine Learning"))]
    ok(f"workshop、扩展摘要、Findings、主办方的别的会、同名的专著，都不算 {got}", got == [4] * 7)
    X = "Lecture Notes in Computer Science"
    got = [at(X, b) for b in ("Computer Vision – ECCV 2014", "Advances in Cryptology – CRYPTO 2018", "Theory of Cryptography", "Automata, Languages, and Programming", "Computer Vision", "Computer Vision – ECCV 2018 Workshops", X, "")] + [at("DROPS", doi="10.4230/lipics.icalp.2016.1")]
    ok(f"论文集都叫 Lecture Notes 的，看它是哪一本；LIPIcs 看 DOI {got}", got == [2, 1, 2, 2, 4, 4, 4, 4, 2])
    asked = []
    net = types.SimpleNamespace(json=lambda u, q, **k: asked.append(q["filter"]) or {"message": {"items": [{"DOI": "10.1007/A_1", "container-title": [X, "Computer Vision – ECCV 2014"]}, {"DOI": "10.1007/a_2", "container-title": [X]}]}})
    P = [dict(doi="10.1007/a_1", journal=X, book=X), dict(doi="10.1007/a_2", journal=X), dict(doi="10.1007/a_3", journal=X, book="Computer Vision – ECCV 2020"), dict(doi="10.1000/b", journal="Test Journal", book="Test Journal")]
    rank.easy(net, P)
    ok(f"只问还不知道是哪一本的，一次问完 {asked}", asked == ["doi:10.1007/a_1,doi:10.1007/a_2"] and [p.get("book") for p in P] == ["Computer Vision – ECCV 2014", None, "Computer Vision – ECCV 2020", "Test Journal"])
    names = "Ann Lee, Bo Xu, Cy Fox"

    def w(k, title, doi, src, kind="conference-paper", typ="conference", ver="publishedVersion", year=2017, raw="", **x):
        return dict(dict(id=f"x/W{k}", doi="https://doi.org/" + doi if doi else None, title=title, type=kind, publication_year=year, publication_date=f"{year}-06-01", authorships=[dict(author=dict(id=None, display_name=n), raw_author_name=n, institutions=[]) for n in names.split(", ")],
                         primary_location=dict(source=dict(display_name=src, type=typ), version=ver, raw_source_name=raw), locations=[], referenced_works_count=9), **x)
    arx, nips, vol = "10.48550/arxiv.1706.03762", "neural information processing systems", "Advances in Neural Information Processing Systems 30"
    put = lambda *L: works.merge({x["id"]: x for x in L}, {x["id"]: (0, "确认", "x") for x in L}, {}, False, None)[0]
    A = w(1, "Attention is what every small network needs", arx, nips, raw=vol)
    p = put(A)[0]
    rank.grade(p)
    ok(f"NeurIPS 不编 DOI，登记的是 arXiv 的：按会议分档，名字用论文集的 {p['tier'], N.journal(p)}", not p["is_pre"] and p["tier"] == 1 and p["pre"] == [arx] and N.journal(p) == vol)
    ok("论文集的名字：丛书的写是哪一本；别的照 Crossref 的写法；提醒里也用原名", N.journal(dict(p, jname=X, book="Computer Vision – ECCV 2014")) == "Computer Vision – ECCV 2014" and N.journal(dict(p, jname="2016 CVPR")) == "2016 CVPR" and N.journal(dict(p, book="")) == nips
       and N.journal(dict(p, kind="article", journal="Test Journal", book="Test J.")) == "Test Journal" and cite.told(A).endswith(f"（Ann Lee，{vol}，2017）"))
    ok("真的只是预印本的，还是预印本", all(put(x)[0]["is_pre"] for x in (w(2, "A", arx, "arXiv", typ="repository", ver="submittedVersion"), w(3, "A", arx, nips, kind="preprint"), w(4, "A", arx, "SSRN Electronic Journal", typ="journal"), w(5, "A", arx, nips, ver="submittedVersion"), w(6, "A", "10.1101/2020.01.01.123456", nips))))
    P = put(A, w(7, A["title"], "10.1109/cvpr.2017.1", "Another Conference"))
    ok("另有出版社 DOI 的，以它为准，不变成两篇", len(P) == 1 and P[0]["doi"] == "10.1109/cvpr.2017.1" and P[0]["pre"] == [arx])
    P = put(A, w(8, "Attention is what every small deep network needs", "10.1000/j", "Test Journal", kind="article", typ="journal", year=2018))
    ok(f"会议论文和后来题目相近的期刊论文是两篇 {[p['title'] for p in P]}", len(P) == 2)
    ok("清单里认出来的也一样：会议的记录不让位给别的同题记录", cite.one([A, w(9, A["title"], "10.1000/k", "Test Journal")]) == [A])
    b = cite.made({"DOI": "10.1007/a_9", "type": "book-chapter", "title": ["A chapter"], "container-title": [X, "Computer Vision – ECCV 2014"], "author": [{"given": "Ann", "family": "Lee"}]})
    ok("照 Crossref 的登记拼的记录，也带着是哪一本", put(b)[0]["book"] == "Computer Vision – ECCV 2014")
    head = "A test of protein folding in small cells under pressure\nLi Wang, Bo Chen, Xiaoming Zhang\n"
    q = paper(doi=arx, pre=[arx], locs=[])
    got = [C.check([head + x + "\n" + FILL, FILL + REFS], dict(q))[1] for x in ("arXiv:1706.03762v7  [cs.CL]  2 Aug 2023", "https://doi.org/10.48550/arXiv.1706.03762", "Test Journal 30 (2017), Long Beach, CA, USA.")]
    ok(f"这样的论文，手上是哪一版：印着 arXiv 编号或它的 DOI 的是预印本，印着会议名字的是正式版 {got}", got == ["预印本", "预印本", "正式版"])
    foot = "Cells fold proteins under pressure.\n" * 20
    foot, icml = head + foot + "Proceedings of the 40 th International Conference on Machine\nLearning, Honolulu, Hawaii, USA. PMLR 202, 2023.\n" + foot + FILL, dict(journal="International Conference on Tests", book="Proceedings of the 40th International Conference on Machine Learning")
    got = [C.check([foot, FILL + REFS], paper(doi=arx, pre=[], locs=[], kind=k, **icml))[1] for k in ("conference-paper", "article")]
    ok(f"论文集的名字印在第一页左下角的，也认得出是正式版；期刊论文不这样认 {got}", got == ["正式版", "版本待核"])
    base, was_, ns = tempfile.mkdtemp(), (C.read, F.chain), types.SimpleNamespace

    def got_from(u):                                    # 假装从这个网址下到了一份什么会议名都没印的 PDF
        F.chain = lambda *a: iter([("开放获取地址", u, None)])
        p = paper(n=1, doi=arx, pre=[], locs=[], **icml)
        F.get(ns(dead=lambda u: "", alive=set(), save=lambda u, f, *a, **k: (open(f, "w").close(), ("好", ""))[1]), p, {"cut": set()}, base)
        return p["ver"]
    try:
        C.read = lambda f: ([head + FILL, FILL + REFS], {})
        got = [got_from(u) for u in ("https://proceedings.mlr.press/v202/a/a.pdf", "https://raw.githubusercontent.com/mlresearch/v235/main/assets/a/a.pdf", "https://aclanthology.org/N19-1423.pdf", "https://web.archive.org/web/2023id_/https://proceedings.mlr.press/v202/a/a.pdf",
                                       "https://people.a.edu/a.pdf", "https://raw.githubusercontent.com/someone/papers/a.pdf", "https://arxiv.org/pdf/1706.03762")]
    finally:
        C.read, F.chain = was_
        shutil.rmtree(base, ignore_errors=True)
    ok(f"从会议自己的论文集网站下到的就是正式版；别处的看不出来就照实说 {got}", got == ["正式版"] * 4 + ["版本待核"] * 2 + ["预印本"])
    x = [F.publisher(None, paper(doi="10.18653/v1/" + i)) for i in ("n19-1423", "2020.acl-main.703", "2023.findings-emnlp.936", "odd")]
    ok(f"ACL 这些会议的 DOI 直接换算出 PDF 地址 {x}", x == ["https://aclanthology.org/" + i for i in ("N19-1423.pdf", "2020.acl-main.703.pdf", "2023.findings-emnlp.936.pdf")] + [""])
    s, e = "https://link.springer.com/content/pdf/10.1007%2Fa.pdf", dict(doi="10.1016/j.a.2020.1", pii="S0092867420301021", journal="Test Journal")
    x = [F.official(None, paper(**k), u) for k, u in ((dict(doi="10.1007/a"), s), (dict(doi="10.1007/a"), "https://web.archive.org/web/2026id_/" + s), (dict(doi="10.1007/a"), "https://people.a.edu/a.pdf"), (dict(doi="10.1007/a", is_pre=True), s), (dict(doi="10.9999/a"), "https://b.org/a.pdf"),
                                                     (e, "https://www.sciencedirect.com/science/article/pii/S0092867420301021/pdfft"), (e, "https://www.sciencedirect.com/science/article/am/pii/S0092867420301021"))]
    ok(f"从出版社自己的网址下到的是正式版，互联网档案馆存的那一份也算；作者手稿、别处的、预印本不算 {x}", x == [True, True, False, False, False, True, False])
    l = lambda u, v: F.spot(None, q, dict(pdf=None, page=u, oa=True, ver=v, lic=""), "")
    ok("arXiv 不算它的出版社：会议官网上的是正式版，arXiv 上的是预印本", F.named(q) == "" and F.named(paper(doi=arx, is_pre=True)) == arx and l("https://proceedings.neurips.cc/paper/2017/hash/a-Abstract.html", "publishedVersion")["v"] == "正式版" and l("https://arxiv.org/abs/1706.03762", "submittedVersion")["v"] == "预印本")
    q.update(pmcid="", links=[], oa_all=[], pdf_all={}, free=True, date="2017-06-12", year=2017, locs=[dict(pdf=None, page="https://proceedings.neurips.cc/paper/2017/hash/a-Abstract.html", oa=True, ver="publishedVersion", lic="", more=False),
                                                                                                   dict(pdf="https://arxiv.org/pdf/1706.03762", page="https://arxiv.org/abs/1706.03762", oa=True, ver="submittedVersion", lic="", more=False)])
    net = types.SimpleNamespace(quota=None, json=lambda *a, **k: None, text=lambda *a, **k: ("", ""), dead=lambda u: False)
    L = [(c, u.split("/")[2]) for c, u, h in F.chain(net, q, dict(s2={}, core={}, arxiv={}, links=[]), lambda: 0, [], {})]
    ok(f"先去会议官网找正式版，找不到才要 arXiv 的 {L}", L == [("开放获取地址", "proceedings.neurips.cc"), ("预印本", "arxiv.org")])
    q["locs"][0]["page"] = "https://openreview.net/forum?id=kKF8_K-mBbS"
    L = [u for c, u, h in F.chain(net, q, dict(s2={}, core={}, arxiv={}, links=[]), lambda: 0, [], {})]
    ok(f"OpenReview 的网页是脚本画的，直接要它的 PDF {L}", L[0] == "https://openreview.net/pdf?id=kKF8_K-mBbS")
    ok("分档的规则变了，以前分好的要重分", rank.stale(dict(graded=True, ranked=4)) and not rank.stale(dict(graded=True, ranked=rank.RULES)))
    rank.T.clear()
    rank.T.update(was)


def flow():
    """什么时候停下来问用户：候选人不止一位；论文到了 200 篇。只有一位、不到 200 篇的，列完目录自动接着下载；叫停了就不接着下；分区表后来才下到的，重新分档。"""
    import shutil, types, data, fetch, rank, report as R, run, store, who, works
    from common import read_json, write_json
    top, said = tempfile.mkdtemp(), []
    book = store.Store(os.path.join(top, "账本.sqlite3"))
    keep = [(run, x, getattr(run, x)) for x in ("TASKS", "PICK", "QUEUE", "LOCK", "DEAD", "RECENT", "TOLD", "say", "kick", "window", "Net")] + [(works, x, getattr(works, x)) for x in ("gather", "enrich", "attribute", "merge", "mails")] \
        + [(fetch, x, getattr(fetch, x)) for x in ("s2_batch", "core_batch", "arxiv_batch")] + [(data, "reverse", data.reverse), (rank, "load", rank.load), (run.Job, "one", run.Job.one), (who, "resolve", who.resolve)]
    ns, join = types.SimpleNamespace, os.path.join
    talk = lambda: "\n".join(said)
    person = lambda i="A1", **k: dict(dict(kind="person", name="某人", zh="某人", en=["A B"], inst="某大学", home=["I1"], home_name="One University", span={}, career=[["One University", 2010, 2020, 5]], last=["One University"], orcid="", ids=[i], topics=["x"],
                                           stat=dict(works=3, cited=9), jobs=[], edu=[], best=[], mails=[], pages=[], why="测试", named=True), **k)
    paper_ = lambda i: dict(title=f"No. {i} paper about cells", doi="", journal="J", issn=["1111-1111"] if i == 1 else [], date="2020-05-06", year=2020, is_pre=False, pre=[], status="确认", why="x", role=["第一作者"], maybe=False, me=0, nauth=2, ncorr=1, authors=["A B"], units=["U"])

    def one(self, p, only=None):                        # 假装下载
        os.makedirs(self.stage, exist_ok=True)
        f = join(self.stage, f"{p['n']}.pdf")
        open(f, "w").close()
        p.update(file=f, ver="正式版", need=False, role2=True, got_data=True)
        self.put(p)
        self.note(p)

    def listed(n, miss=(), stop=None):                  # 假装列目录：列出 n 篇
        def gather(net, w, say):
            if stop:
                write_json(run.rec(stop, "停止"), dict(task=run.queue()[0]["name"]))
            return None, {}, {}, "", [], list(miss)
        works.gather, works.merge = gather, lambda *a: ([paper_(i) for i in range(1, n + 1)], [])
    go = lambda f, **k: f(ns(**dict(dict(plan=None, main=False, have=None, max_mb=None, paper_mb=None, no_data=False), **k)))
    plan = lambda k, **o: go(run.plan_, **dict(dict(picks=[k], out=top, label=None, since=None, until=None), **o))
    wait = lambda *b: (said.clear(), run.wait_(ns(dirs=list(b), sec=20)))
    try:
        for x in ("TASKS", "PICK"):
            setattr(run, x, join(top, x))
        for x in ("QUEUE", "LOCK", "DEAD", "RECENT", "TOLD"):
            setattr(run, x, join(top, "TASKS", x + ".json"))
        run.say, run.window, run.kick = said.append, lambda: False, lambda: not run.queue()      # 假装后台进程留不住：由 wait 在这里接着做，不另开进程
        run.Net = lambda: ns(broke="", busy="", down={}, wall={}, rest={}, stop=None, store=book, fresh=lambda: None, trouble=lambda: "连不上", json=lambda *a, **k: None, resting=lambda h: "", notes=lambda *a: "", thrift=lambda: "额度只剩 9 次")
        works.enrich, works.attribute, works.mails = (lambda *a: None), (lambda *a: {}), (lambda *a: [])
        fetch.s2_batch = fetch.core_batch = fetch.arxiv_batch = data.reverse = lambda *a: {}
        rank.load, run.Job.one = lambda *a, **k: rank.T, one
        rank.T.clear()
        rank.T.update(issn={"1111-1111": [1, "新锐 1 区", 0]}, name={}, ccf={}, conf=[], jif={}, src=["表"], zones=True)

        # 一、认人
        q = ns(name="某人", at=["某大学"], en=None, field=None)
        who.resolve = lambda net, a: person()
        run.who_(q)
        ok("额度快用完了，查完人提醒 AI 一句", talk().endswith("【提醒】额度只剩 9 次"))
        ok("只有一位候选人：不问，直接给下一步的命令", "【查到一位】" in talk() and "不要停下来等回答" in talk() and "run.py plan P" in talk() and "回答“是”" not in talk() and "回复“" not in talk())

        def many(net, a):
            raise who.Choose("", "many", [person("A1"), person("A2", orcid="0000-0001-0000-0002", topics=["y"])], 3)
        who.resolve = many
        said.clear()
        run.who_(q)
        t = talk().split(R.LINE)[1].strip()
        ok("有好几位候选人：照用户给的写法问\n" + t, t.startswith("我查到有多个候选人：\n\n候选人1：某人（A B）\n- 现在的单位") and "\n\n候选人2：某人（A B）\n" in t and "- ORCID：0000-0001-0000-0002" in t and "\n\n你要下载的论文的人是哪个？ 回复“候选人X”\n" in t and "还有大约 3 位" in t)
        ok("每一位都给出接下来的命令", talk().count("：run.py plan P") == 2 and all(read_json(join(run.PICK, f))["picked"] for f in os.listdir(run.PICK) if read_json(join(run.PICK, f))["ids"] == ["A2"]))
        for kind, word in (("check", "先自己核实"), ("none", "先自己想办法"), ("later", "再运行同一条命令")):
            def vague(net, a):
                raise who.Choose("某种情况", kind, [person()] if kind == "check" else [])
            who.resolve = vague
            said.clear()
            try:
                run.who_(q)
                ok("认不定时退出码是 3", False)
            except SystemExit as e:
                ok(f"认不定（{kind}）：先让 AI 自己想办法", e.code == 3 and word in talk())

        # 二、不到 200 篇：列完目录自动接着下载
        k, base = run.ticket(person()), join(top, "某人的论文")
        listed(3)
        plan(k)
        ok("一条 plan 命令就够，后面不用再问", "自动接着下载全部" in talk() and "run.py wait" in talk())
        wait(base)
        S = read_json(run.state_file(base))
        note = "某人共发表 3 篇论文（2020 年），不到 200 篇，直接下载全部论文。"
        ok("不到 200 篇：直接下载全部", S["opt"]["tier"] == 4 and S["opt"]["auto"] is True and not run.queue() and [bool(p.get("file")) for p in S["papers"]] == [True] * 3)
        ok("论文放进档次文件夹，没有论文的不建", sorted(os.listdir(base)) == ["Top5%（1区）", "others", S["doc"]] and [x[:18] for x in os.listdir(join(base, "Top5%（1区）"))] == ["2020-05-06_J_No. 1"] and len(os.listdir(join(base, "others"))) == 2)
        ok("最后的话：不提方案，写明认定的是谁", "共 3 篇，已下载 3 篇" in talk() and "方案" not in talk() and "这次认定的人是：某人（A B），某大学。如果不是这个人，请再给一些信息" in talk())
        d = dict(state="排队", note=note, nid=1)
        ok("「共有多少篇，直接下载全部」只说一遍", run.news(base, d) == note and run.news(base, dict(d, state="运行")) == "" and run.news(base, dict(d, nid=2)) == note and run.news(base, dict(state="运行")) == "")
        ok("用户自己选的候选人，最后不用再提醒", R.whom(dict(who=person(picked=True))) == "")

        # 三、200 篇的分界
        def ask(n, **o):
            listed(n)
            t = dict(mode="plan", base=join(top, f"{n}"), pick=k, label="某人", opt=dict(dict(role="all", tier=None, data=True, max_mb=50, paper_mb=100), **o))
            return run.do_plan(t, None), t.get("next")
        t, nxt = ask(199)
        ok("199 篇：不问，直接下载全部", nxt and nxt["opt"]["tier"] == 4 and t == "某人共发表 199 篇论文（2020 年），不到 200 篇，直接下载全部论文。")
        t, nxt = ask(200, tier=2)
        ok("用户一开始就说了范围：多少篇都不问", nxt["opt"]["tier"] == 2 and "只下载排名前 20% 的第 1 梯队期刊的论文" in t and "不到" not in t)
        t, nxt = ask(200)
        ok("200 篇：请用户选四个方案", nxt is None and "某人共发表 200 篇论文（2020 年）：\n方案1：下载该领域排名前 5% 的旗舰期刊，总共1篇。" in t and "方案4：下载所有论文，总共200篇。\n\n请选择一种方案。" in t)
        said.clear()
        try:
            go(run.go_, dirs=[join(top, "200")])
            ok("到了 200 篇、还没选方案的，不许直接下载", False)
        except SystemExit as e:
            ok("到了 200 篇、还没选方案的，不许直接下载", "请选择一种方案" in str(e.code) and not run.queue())
        go(run.go_, dirs=[join(top, "200")], plan="1")
        wait(join(top, "200"))
        S = read_json(run.state_file(join(top, "200")))
        ok("选了方案1：只下载那 1 篇，汇报里写方案1", S["opt"]["tier"] == 1 and S["opt"]["auto"] is False and sum(bool(p.get("file")) for p in S["papers"]) == 1 and "选中 1 篇，已下载 1 篇" in talk() and R.scope(S["opt"]).startswith("方案1"))
        said.clear()
        go(run.go_, dirs=[join(top, "200")])
        ok("接着下载：还是上一次的方案", run.queue()[0]["opt"]["tier"] == 1 and run.queue()[0]["opt"]["auto"] is False)
        run.requeue(lambda L: [])
        ok("一篇都没有：多半认错了人，不往下做", "没有列出论文" in ask(0)[0] and ask(0)[1] is None)
        shutil.rmtree(base, ignore_errors=True), run.forget(base)
        listed(2, ["甲库", "甲库", "乙库"])
        run.do_plan(dict(mode="plan", base=base, pick=k, label="某人"), None)
        ok("没查成的论文库，同一个只写一次", read_json(run.state_file(base))["miss"] == ["甲库", "乙库"])
        listed(3, ["OpenAlex（作者编号）"])
        try:
            run.do_plan(dict(mode="plan", base=join(top, "没列全"), pick=k, label="某人"), None)
            ok("目录没列全：不能当成全部论文往下做", False)
        except SystemExit as e:
            ok("目录没列全：不能当成全部论文往下做", "没有列全" in str(e.code) and not os.path.exists(run.state_file(join(top, "没列全"))))

        # 四、列目录时用户叫停了
        shutil.rmtree(base, ignore_errors=True), run.forget(base)
        listed(3, stop=base)
        plan(k)
        wait(base)
        ok("叫停了就不接着下载", "已按要求停下" in talk() and not run.queue() and not os.path.exists(join(base, "others")))
        go(run.go_, dirs=[base])
        wait(base)
        ok("说「接着下载」：不写方案也行", "共 3 篇，已下载 3 篇" in talk())

        # 五、两个人：一个不到 200 篇，一个要选方案。等目录都列完，只问一次
        b = run.ticket(person("A9", name="另一人", zh="另一人"))
        n = iter((3, 200))

        def two(net, w, say):
            i = next(n)
            works.merge = lambda *a: ([paper_(j) for j in range(1, i + 1)], [])
            return None, {}, {}, "", [], []
        works.gather = two
        shutil.rmtree(base, ignore_errors=True), run.forget(base)
        go(run.plan_, picks=[k, b], out=top, label=None, since=None, until=None)
        other = join(top, "另一人的论文")
        wait(base, other)
        ok("一群人：要选的那位请用户选，不用选的那位照样下载", "另一人共发表 200 篇论文" in talk() and "请选择一种方案" in talk() and talk().count("请选择一种方案") == 1)
        wait(base, other)
        ok("不用选的那位下载完了", "共 3 篇，已下载 3 篇" in talk() or "已经结束，前面汇报过了" in talk())

        # 六、期刊分区表先前没下载成功：都在 others 里，后来下到了就重新分档，搬到该放的文件夹
        S = read_json(run.state_file(base))
        for p in S["papers"]:
            p["tier"] = 4
        S["graded"] = rank.T["zones"] = False
        run.Job(base, S, None).finish()
        ok("没分成档次的，汇报里要说", sorted(os.listdir(base)) == ["others", S["doc"]] and "期刊分区表这次没有下载成功" in R.message(S, base))
        rank.load = lambda *a, **k: rank.T.update(zones=True)
        run.Job(base, S, ns(fresh=lambda: None)).finish()
        ok("分区表后来下到了：重新分档，搬到该放的文件夹", sorted(os.listdir(base)) == ["Top5%（1区）", "others", S["doc"]] and S["graded"] is True and "期刊分区表" not in R.message(S, base))

        # 七、在旧的结果文件夹上重新列目录：论文库的登记变了，或者核对的规则改进了
        shutil.rmtree(base, ignore_errors=True), run.forget(base)
        listed(7)
        plan(k)
        wait(base)
        S = read_json(run.state_file(base))
        for p in S["papers"]:
            p.update(oa=f"W{p['n']}", searched="AI")
        S["papers"][5]["judged"], S["papers"][0]["ver"], S["papers"][0]["url"] = "确认", "版本待核", "http://arxiv.org/pdf/hep-ph/0703042"
        write_json(run.state_file(base), S)
        P = [dict(paper_(i), oa=f"W{i}", pdf_all={f"W{i}": False}) for i in (1, 2, 3)]
        P[0]["pdf_all"]["W4"], P[2]["status"] = True, "待核"
        P[1].update(title="Two under a new name", doi="10.1000/new", issn=["1111-1111"], oa="W9", pdf_all={"W9": False, "W2": True})
        alien = [dict(title=f"No. {i} paper about cells", doi="", kind="多半是同名的人：x", year=2020, oa=f"W{i}") for i in (5, 6)]
        works.gather, works.merge = (lambda *a: (None, {}, {}, "", [], [])), lambda *a: ([dict(p) for p in P], [dict(x) for x in alien])

        def redo():
            run.do_plan(dict(mode="plan", base=base, pick=k, label="某人"), None)
            return read_json(run.state_file(base))
        S = redo()
        ok("同一个版本重列：原来确认的不变回待核；编号不变；AI 核对过的留着", [(p["n"], p["status"]) for p in S["papers"]] == [(1, "确认"), (2, "确认"), (3, "确认"), (6, "确认")] and S["papers"][0]["ver"] == "预印本" and [x["oa"] for x in S["other"]] == ["W5"])
        S["papers"][1]["file"] = None
        write_json(run.state_file(base), dict(S, ver="0.1"))
        S = redo()
        ok("换了新版本重列：按新规则重新核对，没下到的重新找", [p["status"] for p in S["papers"]] == ["确认", "确认", "待核", "确认"] and [bool(p.get("searched")) for p in S["papers"]] == [True, False, True, True])
        S["opt"] = dict(role="all", tier=4, data=False)
        S["papers"][1]["file"] = join(S["papers"][1]["dir"], os.listdir(S["papers"][1]["dir"])[0])
        J = run.Job(base, S, None)
        J.select(), J.arrange(), J.sweep()
        t = {a: sorted(os.listdir(join(run.rec(base), a[4:]) if a[0] == "_" else join(base, a))) for a in ("Top5%（1区）", "others", "_记录/待核", "_记录/不是本人", "_记录/不再单列")}
        T, head = lambda i: f"2020-05-06_J_No. {i}", lambda s: s[:18]      # 临时文件夹的路径长的电脑上，题目后面会被截短：只比前面
        ok(f"重新归位：改了题目的跟着改名，并进别的论文的、同名的人的移走，不在这次范围里的不动 {t}", {a: [head(x) for x in L] for a, L in t.items()} == {"Top5%（1区）": [T(1), head("2020-05-06_J_" + P[1]["title"])], "others": [T(6), T(7)], "_记录/待核": [T(3)], "_记录/不是本人": [T(5)], "_记录/不再单列": [T(4)]}
           and all(os.path.isfile(p["file"]) for p in S["papers"]) and not S["stuck"])
        ok("移走了哪些，最后的话里说一声 " + R.moved(S, base), "有 2 篇重新核对后不是本人的或者拿不准的、1 篇其实是别的论文的预印本" in R.message(S, base) and not R.moved(dict(S, gone=[], papers=S["papers"][:2]), base))

        # 八、AI 陷进循环，一遍遍查人：先提醒，再查就停
        who.resolve = lambda net, a: person()
        said.clear()
        for _ in range(4):
            run.who_(ns(name="同一个人", at=[], en=None, field=None))
        ok("同一条命令反复跑：提醒不要再跑", talk().count("不要再重复运行") == 1)
        for i in range(70):
            book.tick("查人")
        try:
            run.who_(q)
            ok("一小时里查人查得太多：先停下", False)
        except SystemExit as e:
            ok("一小时里查人查得太多：先停下", e.code == 3 and "先停一停" in talk())
    finally:
        for o, x, v in keep:
            setattr(o, x, v)
        book.close()
        shutil.rmtree(top, ignore_errors=True)


def resume():
    """接着做的规则：批量打听的结果存盘、不重问；一趟里处理过的论文不从头再试；arXiv 成批查。"""
    import shutil, time, types, fetch as F, run
    base = tempfile.mkdtemp()
    try:
        calls, P = [], [dict(doi="10.1/a"), dict(doi="10.1/b")]

        def fn(net, papers, done):
            calls.append(len(papers))
            done.update(p["doi"] for p in papers)
            return {papers[0]["doi"]: "x"}

        def boom(net, papers, done):
            calls.append(-1)
            raise OSError("连不上")
        a = run.Later(base, "s2", fn, None, P, time.time() + 5)
        ok("批量打听：结果取得到", a.get("10.1/a") == "x" and "10.1/b" not in a)
        ok("批量打听：问过的不再问", run.Later(base, "s2", fn, None, P, time.time() + 5).get("10.1/a") == "x" and calls == [2])
        ok("批量打听：问不成不拖累下载", run.Later(base, "core", boom, None, P, time.time() + 5).get("10.1/a") is None)
        run.Later(base, "core", boom, None, P, time.time() + 5).get("10.1/a")
        ok("批量打听：刚失败过的十分钟内不再问", calls == [2, -1])

        L = [dict(n=i, title=f"T{i}", dir=None) for i in (1, 2, 3)]
        S = dict(layout=2, who=dict(kind="person", zh="", en=["A B"], name="某人", mails=[]), opt=dict(role="all", tier=4, data=False), papers=L, other=[], miss=[])
        prog = types.SimpleNamespace(name="任务1", set=lambda **k: None)
        J, seen = run.Job(base, S, None, prog), []
        J.all = L
        J.trip()
        J.one = lambda p: seen.append(p["n"]) or ("cut" if p["n"] == 3 else None)
        J.many(L, workers=1, key="0")
        ok("一趟里做完的记下来，中途停下的不算", sorted(J.ck["done"]["0"]) == [1, 2] and seen == [1, 2, 3])
        J2, seen2 = run.Job(base, S, None, prog), []
        J2.all = L
        J2.trip()
        J2.one = lambda p: seen2.append(p["n"])
        J2.many(L, workers=1, key="0")
        ok("接着做：处理过的跳过，只做剩下的", seen2 == [3] and sorted(J2.ck["done"]["0"]) == [1, 2, 3])
        told, Q = [], [dict(n=i, title=f"T{i}", dir=None, file="x", ver="预印本") for i in range(1, 6)]
        J4 = run.Job(base, S, None, types.SimpleNamespace(name="任务3", set=lambda **k: told.append(k["title"])))
        J4.all, J4.one = Q, lambda p: None
        J4.many(Q, workers=1)
        J4.all, had = [dict(p, file=None) for p in Q], len(told)
        J4.one = lambda p: p.update(file="x")
        J4.many(J4.all, workers=1)
        ok(f"手上已有的在找正式版：说清还剩几篇；第一次下载不说这句 {told[:1]}", told[0] == "T1（已经下好的也在找正式版，这一轮还剩 5 篇）" and not any("正式版" in t for t in told[had:]))
        del told[:]
        J4.S = dict(S, opt=dict(S.get("opt") or {}, data=True))
        J4.all = [dict(n=1, title="甲", file=None), dict(n=2, title="乙", file=None)]
        J4.one = lambda p: p.update(file="x")
        J4.many(J4.all, workers=1)
        J4.tick()
        J4.act = [J4.all[0]]
        J4.tick()
        ok(f"正文都下好、只剩附件的时候说明白 {told}", told[-1] == "甲（正文都下好了，正在收它的附件和数据）" and not any("都下好了" in t for t in told[:2]))
        J3 = run.Job(base, S, None, types.SimpleNamespace(name="任务2", set=lambda **k: None))
        ok("新的一趟从头开始", J3.trip()["done"] == {})

        t1, t2 = "Structure of the human voltage-gated sodium channel", "Deep learning for power cable defect localization"
        feed = f"<feed><entry><id>http://arxiv.org/abs/2101.00001v2</id><title>{t1}</title></entry><entry><id>http://arxiv.org/abs/2101.00002v1</id><title>{t2} revisited</title></entry></feed>"
        asked = []
        net = types.SimpleNamespace(text=lambda url, q, **kw: asked.append(q["search_query"]) or (feed, url))
        done = set()
        got = F.arxiv_batch(net, [dict(title=t1), dict(title=t2), dict(title="Short")], done)
        ok("arXiv 成批查：一次问几篇，题目完全一样才认", got == {flat(t1)[:80]: "2101.00001v2"} and len(asked) == 1 and len(done) == 2)
        card = lambda doi="", who="Li Wang|Bo Chen|Xiaoming Zhang", t="Phase diagram of folding in small cells", v1="": types.SimpleNamespace(text=lambda url, q=None, **kw: ("<feed><title>Query</title><entry><title>" + t + "</title>"
                                                                       + "".join(f"<author><name>{x}</name></author>" for x in who.split("|")) + (f'<arxiv:doi xmlns:arxiv="x">{doi}</arxiv:doi>' if doi else "") + "</entry></feed>" if q else f'<meta name="citation_title" content="{v1}" />' if url.endswith("v1") else "", url))
        u, L = "https://arxiv.org/pdf/nucl-th/0609065", [dict(pdf="http://arxiv.org/pdf/nucl-th/0609065", page=None)]
        got = [bool(F.renamed(n, paper(locs=l), u)) for n, l in ((card("10.1000/TEST.1"), []), (card("10.1000/other.9"), L), (card(), L), (card(), []), (card(who="Li Wang|Tom Hill|Ann Lee"), L), (card(t="Rivers and lakes of the north"), L), (card(t="Rivers and lakes of the north", v1=paper()["title"]), []))]
        ok("arXiv 没有回应：不当成「不是这一篇」，算暂时没核对成", F.renamed(types.SimpleNamespace(text=lambda u, q=None, **k: ("", "连不上")), paper(locs=L), u) is None and F.TEMP.search("题目对不上，arXiv 暂时没有回应，没能核对是不是改过题目"))
        ok(f"预印本改过题目：arXiv 登记的 DOI 是这一篇，论文库说是同一篇、作者也一样，或者第一版的题目就是它，才认 {got}", got == [True, False, True, False, False, False, True])
    finally:
        shutil.rmtree(base, ignore_errors=True)


def walls():
    """人机协同（已停用，代码留着；这里只检查函数，不开浏览器、不响铃）：认验证页、和浏览器通话的格式、提醒窗的规则、没拿到的原因归类。"""
    import types, human as H, remind
    j = H.judge
    ok("验证页：Cloudflare", j(dict(title="Just a moment...", text="Verifying you are human. This may take a few seconds.", len=60)) == "验证" and j(dict(cf=True, len=0)) == "验证")
    ok("验证页：网页上只有一个验证框", j(dict(title="", text="", len=0, frames=["https://challenges.cloudflare.com/cdn-cgi/challenge-platform/x"])) == "验证")
    ok("验证页：中文", j(dict(title="安全验证", text="请完成下方验证后继续访问", len=14)) == "验证")
    ok("拒绝访问不叫人", j(dict(title="Access Denied", text="You don't have permission to access this page on this server.", len=60)) == "拒绝")
    ok("正常的论文网页不算验证页", j(dict(title="Human verification of protein structures", text="x" * 5000, len=5000)) == ""
       and j(dict(title="A paper", text="Abstract. We report ...", len=900, frames=["https://www.google.com/recaptcha/api2/anchor"])) == "")
    ok("没有权限的网页不算验证页", j(dict(title="A paper", text="Purchase access to this article. Log in to view the PDF.", len=60)) == "" and H.PAY.search("Access through your institution"))

    def echo(text):                                     # 发一条、收一条：先只到半帧，再到齐
        sent = []
        a, b = H.Wire.__new__(H.Wire), H.Wire.__new__(H.Wire)
        a.s = types.SimpleNamespace(settimeout=lambda t: None, sendall=sent.append)
        a.send(text)
        b.buf, b.parts = bytearray(sent[0][:3]), []
        half = b._frame()
        b.buf += sent[0][3:]
        f = b._frame()
        return half is None and f is not None and f[0] and f[1] == 1 and f[2].decode("utf-8") == text and not b.buf
    ok("和浏览器通话：长短消息都原样收发", all(echo(t) for t in ("", "好", "x" * 200, "论文" * 40000)))
    ok("没拿到的原因归类", H.short("等了 5 分钟，没有人来过验证") == "没人来过验证" and H.short("没有权限（网页上写着要订阅、购买或登录）") == "没有权限" and H.short("网站拒绝访问") == "网站拒绝访问")
    ok("经过图书馆代理后到了出版社", H.arrived("https://www-nature-com.ezproxy.x.edu/articles/1", "www.nature.com") and not H.arrived("https://login.ezproxy.x.edu/login", "www.nature.com"))
    ok("验证页出现 8 秒才响铃，一次响 10 秒，没人理一分钟后再响", (H.WAIT, remind.RING, remind.AGAIN) == (8, 10, 60))
    ok("用户在不在浏览器里：没有浏览器时算不在", remind.attending(0) is False and remind.attending(None) is False)
    ok("提醒窗上的倒计时", remind.clock(125) == "2 分 05 秒" and remind.clock(9) == "9 秒")
    ok("提醒窗的两种说法", set(remind.TEXT) == {"验证", "登录"} and all(len(v) == 4 for v in remind.TEXT.values()))


def guards():
    """删除被 AI 客户端拦下时不出错；叫停只认写着名字的任务，叫停后不再联网、不再等慢的库；方案表照用户给的写法。"""
    import concurrent.futures, shutil, time, types, pdfcheck, rank, report as R, run, works
    from common import Net, move, rm, rmtree, shift, write_json
    rank.T.update(zones=True)
    base = tempfile.mkdtemp()
    try:
        d, f = os.path.join(base, "a", "b"), os.path.join(base, "a", "b", "x.txt")
        os.makedirs(d)
        open(f, "w").close()
        real = os.remove, os.unlink, os.rmdir, shutil.rmtree

        def refuse(*a, **k):
            raise OSError("[safe-delete] 操作失败: exit 5")

        def bulk(*a, **k):
            raise SystemExit(1)
        for name, fake in (("删除被拦下（报错）", refuse), ("删除被拦下（批量删除防护）", bulk)):
            os.remove = os.unlink = os.rmdir = shutil.rmtree = fake
            try:
                r = (rm(f), rm(d), rmtree(os.path.join(base, "a")))
            except BaseException as e:                  # 含 SystemExit：不能让它把整个流程带走
                r = repr(e)
            finally:
                os.remove, os.unlink, os.rmdir, shutil.rmtree = real
            ok(f"{name}：不出错，东西还在 {r}", r == (False, False, False) and os.path.exists(f))
        ok("搬整个文件夹", shift(os.path.join(base, "a"), os.path.join(base, "c")) and os.path.isfile(os.path.join(base, "c", "b", "x.txt")) and not os.path.exists(os.path.join(base, "a")))
        ok("搬不动就留在原地", shift(os.path.join(base, "没有这个"), os.path.join(base, "e")) is False and not os.path.exists(os.path.join(base, "e")))
        move(os.path.join(base, "c", "b", "x.txt"), os.path.join(base, "新的", "y.txt"))
        ok("搬文件：目的文件夹不在就建", os.path.isfile(os.path.join(base, "新的", "y.txt")) and not os.path.exists(os.path.join(base, "c", "b", "x.txt")))
        ok("能删的照常删", rm(os.path.join(base, "新的", "y.txt")) and rm(os.path.join(base, "新的")) and rmtree(os.path.join(base, "c")) and rm(os.path.join(base, "本来就没有")))

        S = dict(layout=2, who=dict(kind="person", zh="", en=["A B"], name="某人", mails=[], orcid="", ids=["A1"], topics=["x"], why="测试"), label="某人",
                 opt=dict(role="all", tier=4, data=False, max_mb=50, paper_mb=100), papers=[], other=[], miss=[])
        J = run.Job(base, S, None, types.SimpleNamespace(name="任务A", set=lambda **k: None))
        os.makedirs(run.rec(base), exist_ok=True)
        write_json(run.rec(base, "停止"), dict(task="任务B"))
        other = J.stopped()
        J.st_t = 0
        write_json(run.rec(base, "停止"), dict(task="任务A"))
        ok("停止的记号只对写着名字的那个任务管用", other is False and J.stopped() is True and J.halt() is True)
        fut = concurrent.futures.Future()
        J.ctx["back"] = fut
        t = time.time()
        ok("叫停以后不再等慢的数据库", J.back() is None and time.time() - t < 2)
        fut.set_result({"10.1/a": ["x"]})
        ok("数据库查完了就用它的结果", J.back() == {"10.1/a": ["x"]})
        net = Net()
        net.stop = lambda: True
        ok("叫停以后不再发新的请求", net.request("https://example.invalid/x") is None and net.save("https://example.invalid/x.pdf", os.path.join(base, "x.pdf"), 1 << 20)[0] != "好")
        write_json(run.state_file(base), S)
        ok("后台进程被强行结束以后，补上清单和汇报", run.settle(base, "某人_go").startswith("【已按要求停下") and os.path.getsize(run.rec(base, "结果.txt")) > 20)
        q0 = run.QUEUE
        run.QUEUE = os.path.join(base, "队列.json")
        try:
            write_json(run.QUEUE, [dict(name="a_go", base=base, mode="go"), "乱写的", dict(name="b", base=base, mode="别的"), dict(base=base, mode="go"), dict(name="c_human", base=base, mode="human")])
            ok("队列里只认写对了的任务，停用了的人机协同不做", [x["name"] for x in run.queue()] == ["a_go"])
        finally:
            run.QUEUE = q0

        P = [dict(n=i, title=f"T{i}", doi="", journal="J", year=y, status=st, tier=t, role=["第一作者"], maybe=False, me=0, nauth=3, ncorr=1)
             for i, (y, st, t) in enumerate([(2010, "确认", 1), (2018, "确认", 2), (2025, "待核", 4), (2020, "排除", 1)], 1)]
        text = R.plan_table(dict(S, papers=P), base)
        want = ("某人共发表 3 篇论文（2010 年–2025 年），其中 1 篇还拿不准是不是本人的：\n方案1：下载该领域排名前 5% 的旗舰期刊，总共1篇。\n方案2：下载排名前 20% 的第 1 梯队期刊，总共2篇。\n"
                "方案3：下载排名前 50% 的主流期刊，总共2篇。\n方案4：下载所有论文，总共3篇。\n\n请选择一种方案。")
        ok("方案表照用户给的写法", want in text)
        ok("只有一年、没有待核时的写法", "某人共发表 1 篇论文（2010 年）：\n方案1：" in R.plan_table(dict(S, papers=P[:1]), base))
        ok("方案的新写法", [run.parse_plan(x) for x in ("1", "方案3", " 方案 4 ", "D")] == [(1, False), (3, False), (4, False), (4, False)])
    finally:
        shutil.rmtree(base, ignore_errors=True)
    w = lambda name, doi="": dict(type="article", doi=doi, primary_location=dict(source=dict(display_name=name)))
    ok("工作论文、讨论稿算预印本", works.is_pre(w("Federal Reserve Bank of Dallas, Globalization and Monetary Policy Institute Working Papers", "10.24149/gwp257")) and works.is_pre(w("NBER", "10.3386/w12345"))
       and works.is_pre(w("IZA Discussion Papers")) and not works.is_pre(w("Deep Sea Research Part I Oceanographic Research Papers")) and not works.is_pre(w("Nature", "10.1038/nature13306")))
    ok("印着 Working Paper No. 的是发表前的稿子", pdfcheck.WP.search("Globalization Institute Working Paper No. 257") and pdfcheck.WP.search("Discussion Paper Series") and not pdfcheck.WP.search("as shown in this working paper, we"))


def broken():
    """出版社的网站时通时断：不连累 doi.org 和别的出版社；第二轮只重试出故障的网址。"""
    import shutil, types, requests, fetch as F, run
    from common import Net
    net, sent, bad = Net(cache=False), [], [True]
    net._pause = lambda *a: None

    def ask(method, url, **k):
        sent.append(url)
        if "10.1103/" in url and bad[0]:
            raise requests.ConnectTimeout(request=types.SimpleNamespace(url="https://journals.pub-a.org/x"))
        return types.SimpleNamespace(status_code=200, ok=True, url="https://journals.pub-a.org/y" if "10.1103/" in url else "https://pub-b.org/y", headers={})
    net.s.request = ask
    go = lambda doi: net.request("https://doi.org/" + doi, tries=1)
    for i in range(8):
        go(f"10.1103/{i}")
    bad[0] = False
    ok("连着 8 次断在出版社那里：只停那一家", net.down == {"journals.pub-a.org": "连不上"} and not net.dead("https://doi.org/10.1088/a") and go("10.1088/a").ok)
    n = len(sent)
    ok("那一家的其他论文先跳过，不逐篇干等", go("10.1103/z") is None and len(sent) == n and net.dead("https://doi.org/10.1103/z") == "连不上")
    net.fresh()
    ok("新的一轮再去试，通了就把失败次数清零", go("10.1103/z").ok and net.strike["journals.pub-a.org", "net"] == 0)

    base, chain, tried, back = tempfile.mkdtemp(), F.chain, [], {}
    try:
        F.chain = lambda *a: iter([("甲", "https://a.org/1", None), ("乙", "https://b.org/2", None), ("丙", "https://c.org/3", None)])
        net = types.SimpleNamespace(dead=lambda u: "", alive={"b.org"}, save=lambda u, *a, **k: tried.append(u) or ("失败", back.get(u, "没有这个页面（404）")))
        p, ctx = paper(n=1, locs=[]), {"part": {"1": []}, "cut": set()}
        back["https://b.org/2"] = "连不上"
        F.get(net, p, ctx, base)
        ok("有网址出故障的，值得再试一轮", F.again(p, net) and len(tried) == 3)
        ctx["part"] = {}
        run.Job.retry(types.SimpleNamespace(ctx=ctx, F=F), [p])
        F.get(net, p, ctx, base)
        ok(f"第二轮只重试出故障的那个网址，别的结果留着 {tried[3:]}", tried[3:] == ["https://b.org/2"] and len(p["saw"]) == 3 and len(p["tried"]) == 3)
        back.clear()
        ctx["part"] = {}
        run.Job.retry(types.SimpleNamespace(ctx=ctx, F=F), [p])
        F.get(net, p, ctx, base)
        ok("都有结论了，不用再试", not F.again(p, net) and tried[4:] == ["https://b.org/2"])
        X = ["http://arxiv.org/pdf/1901.00804", "https://arxiv.org/abs/1901.00804", "https://arxiv.org/pdf/1901.00804v2", "https://arxiv.org/abs/hep-ph/0506072v2", "http://arxiv.org/pdf/hep-ph/0506072"]
        ok("认得出 arXiv 网址里的编号", [F.arx(u) for u in X + ["https://a.org/1", None]] == ["1901.00804"] * 3 + ["hep-ph/0506072"] * 2 + ["", ""])
        F.chain = lambda *a: iter([("机构库", u, None) for u in X[:3]])
        n, q = len(tried), paper(n=2, locs=[])
        F.get(net, q, {"cut": set()}, base)
        ok("同一篇 arXiv 论文换几种网址，只去一次", tried[n:] == X[:1] and len(q["saw"]) <= 3)
        n, back[X[0]] = len(tried), "连不上"
        F.get(net, paper(n=3, locs=[]), {"cut": set()}, base)
        ok("那一次是网络故障的，换个网址再试", tried[n:] == X[:2])
        n = len(tried)
        F.get(net, paper(n=4, locs=[], file=__file__, ver="预印本", url=X[2]), {"cut": set()}, base)
        ok("手上已经有这一份的，不再去下", len(tried) == n)
    finally:
        F.chain = chain
        shutil.rmtree(base, ignore_errors=True)


def attach():
    """期刊附件：网页和 XML 里认得出附件，名字前面加上叫法，Source Data 归原始数据；单个 100MB 以内都下，合计不设上限；不重复下载；没拿到的写明原因和网址。"""
    import argparse, io, shutil, types, zipfile, data as D, report as R, repos, run
    from common import MB, Net
    esm = "https://static-content.springer.com/esm/art%3A10.1038%2Fs41586-019-1801-3/MediaObjects/41586_2019_1801_MOESM"
    page = (f'<a href="https://www.nature.com/nature/for-authors/supp-info">Supplementary information guide</a><a href="#MOESM1">Supplementary Information</a><h3><a class="print-link" data-test="supp-info-link" href="{esm}1_ESM.pdf" data-supp-info-image="">Supplementary Information</a></h3>'
            f'<a data-track="click" href="{esm}2_ESM.pdf">Reporting Summary</a><a href="{esm}3_ESM.xlsx">Source Data Fig. 1 (XLSX 22 kb)</a><a href="/articles/s41586-019-1801-3/figures/1">Full size image</a><a href="/articles/s41586-019-1801-3.pdf">Download PDF</a>')
    L = D.listed("https://www.nature.com/articles/s41586-019-1801-3", page)
    ok(f"Nature 网页：三个附件都认出来，图和投稿须知不算 {[x[1] for x in L]}", [(u.rsplit("/", 1)[-1], D.brief(t)) for u, t in L] == [("41586_2019_1801_MOESM1_ESM.pdf", "Supplementary Information"), ("41586_2019_1801_MOESM2_ESM.pdf", "Reporting Summary"), ("41586_2019_1801_MOESM3_ESM.xlsx", "Source Data Fig. 1")])
    one = lambda base, t: [u for u, _ in D.listed(base, t)]
    ask, tab = [], '<div data-url="/hw/node/1/full/group_supplementary_material/1" data-event="click"></div>'
    net = types.SimpleNamespace(text=lambda u: (ask.append(u) or '<textarea>[{"command":"insert","data":"\\u003Ca href=\\u0022\\/suppl\\/gr.1.DC1\\/Supplemental_Info.pdf\\u0022\\u003ESupplemental_Info.pdf\\u003C\\/a\\u003E"},{"command":"settings"}]</textarea>', u))
    ok(f"附件放在「补充材料」标签页里、点开才出来的（冷泉港）：把那一小段取来 {ask}", one("https://g.org/c/1", D.panel(net, "https://g.org/c/1", tab)) == ["https://g.org/suppl/gr.1.DC1/Supplemental_Info.pdf"] and ask == ["https://g.org/hw/node/1/full/group_supplementary_material/1"] and D.panel(net, "https://g.org/", "<p>x</p>") == "" and len(ask) == 1)
    ok("别家的网页：看网址或者看链接上的字", one("https://www.mdpi.com/2073-4409/9/1/1", '<a href="/2073-4409/9/1/1/s1">Supplementary File 1</a><a href="/2073-4409/9/1/1/htm">Full text</a>') == ["https://www.mdpi.com/2073-4409/9/1/1/s1"]
       and one("https://www.aeaweb.org/articles?id=10.1257/a", '<a href="/articles/materials/2396">Supplemental Appendix</a><a href="/journals/data/policy">Data and Code Availability Policy</a>') == ["https://www.aeaweb.org/articles/materials/2396"]
       and one("https://a.org/x", '<a href="/file/download?fileId=9">Supplementary Materials</a><a href="/file/download?fileId=8">Cover letter</a><a href="/supplementary">Supplementary Materials</a>') == ["https://a.org/file/download?fileId=9"]
       and one("https://acp.copernicus.org/articles/21/1/2021/", '<a href="https://acp.copernicus.org/articles/21/1/2021/acp-21-1-2021-supplement.pdf">Supplement</a><!-- <a href="/old_supplementary.pdf">x</a> -->') == ["https://acp.copernicus.org/articles/21/1/2021/acp-21-1-2021-supplement.pdf"]
       and one("https://www.cambridge.org/x", '<a href="https://doi.org/10.1017/S0003055421000083">CrossRef</a><a href="https://iopscience.iop.org/article/10.1088/0954-3899/32/12/S35">Charge fluctuations</a><a href="https://insight.jci.org/articles/view/1/sd/1">View Supplemental data</a>') == ["https://insight.jci.org/articles/view/1/sd/1"]
       and one("https://bmc.org/x", '<a href="/docs/submission-guidelines/supporting-information.pdf">Supporting information</a>') == [])
    X = D.tags('<supplementary-material id="S1"><label>Supplementary Fig. 1</label><media xlink:href="a_MOESM1_ESM.pdf"><caption><p>Legend</p></caption></media></supplementary-material><supplementary-material xlink:href="b.zip"/>'
               '<sec><title>Source data</title><p><media xlink:href="a_MOESM4_ESM.xlsx"><caption><p>Source Data</p></caption></media></p></sec>')
    ok(f"PMC 的 XML：附件和写在别处的 Source Data 都有叫法 {X}", X["a_MOESM1_ESM.pdf"].startswith("Supplementary Fig. 1") and X["a_MOESM4_ESM.xlsx"] == "Source Data" and "b.zip" in X)
    res = lambda url="https://a.org/", **h: types.SimpleNamespace(url=url, headers={k.replace("_", "-"): v for k, v in h.items()})
    ok("文件名：网址里有就用，没有看网站回应", D.called(res(), "https://a.org/x/mmc1.pdf?x=1") == "mmc1.pdf" and D.called(res(Content_Disposition="attachment; filename*=UTF-8''cells-09-00001-s001.pdf"), "https://www.mdpi.com/9/1/1/s1") == "cells-09-00001-s001.pdf"
       and D.called(res(Content_Disposition='attachment; filename="https:/x/S0003sup001.pdf"'), "https://a.org/d") == "S0003sup001.pdf" and D.called(res(url="https://a.org/9_app.pdf"), "https://a.org/materials/2396") == "9_app.pdf"
       and D.called(res(Content_Type="application/zip"), "https://a.org/download?fileId=9") == "download.zip" and D.called(res(Content_Disposition='attachment; filename="' + "附件.pdf".encode("utf-8").decode("latin-1") + '"'), "https://a.org/d") == "附件.pdf")
    ok("Source Data、数据集、复现数据归原始数据，其余归补充材料", [D.sort_of(a, b) for a, b in (("Source Data Fig. 1", "x.xlsx"), ("Dataset S1", "x.xlsx"), ("Supplementary Data 2", "x.csv"), ("", "pnas.1.sd01.xlsx"), ("Supplementary Information", "a_MOESM1_ESM.pdf"), ("Supplementary Table 1", "x.xlsx"), ("Reporting Summary", "x.pdf"))] == ["原始数据"] * 4 + ["补充材料"] * 3)
    ok("正文里提到有附件", all(D.SAID.search(x) for x in ("SUPPLEMENTARY  MATERIALS\nwww.sciencemag.org", "Supporting Online Material", "Source data are provided", "see SI Appendix", "网络附录")) and not D.SAID.search("supporting this notion, cells were supplemented with 5% CO2") and D.FIGS.search("(fig. S8, A)") and not D.FIGS.search("Figure 8"))

    base, sent, web = tempfile.mkdtemp(), [], {}

    def body(f, n, seed=""):                            # n 个字节的真文件：后缀写着什么，内容就是什么
        s = seed.encode()
        if f.lower().endswith(".pdf"):
            return (b"%PDF-1.4 " + s).ljust(n, b"x")[:n]
        if not f.lower().endswith((".xlsx", ".zip")):
            return s.ljust(n, b"x")[:n]
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:              # 只装一个空文件的压缩包正好 100 个字节，其余用注释补足
            z.writestr("a", "")
            z.comment = s.ljust(n - 100, b"x")[:n - 100]
        return b.getvalue()

    class Fake:                                         # 假装联网：web 里写好每个网址给什么：(字节数, 回应头) 或者失败的原因
        wall, down = {}, {}
        dead = staticmethod(lambda u: "")
        text = staticmethod(lambda u, *a, **k: ("", "要人机验证"))
        json = staticmethod(lambda *a, **k: None)
        request = staticmethod(lambda *a, **k: None)

        def save(self, url, path, limit, same=None, **k):
            sent.append(url)
            v = web.get(url, (120, {}))
            if isinstance(v, str):
                return ("网页", ("<html>", url)) if v == "网页" else ("失败", v)
            r = res(url, **v[1])
            if v[0] > limit:
                return "太大", v[0]
            if same and same(v[0], r):
                return "重复", v[0]
            f = path(r) if callable(path) else path
            os.makedirs(os.path.dirname(f), exist_ok=True)
            with open(f, "wb") as h:
                h.write(body(f, *v[::2]))
            return "好", v[0]
    try:
        there = lambda *a: sorted(os.path.relpath(os.path.join(r, f), os.path.join(base, *a)).replace(os.sep, "/") for r, _, fs in os.walk(os.path.join(base, *a)) for f in fs)
        box = lambda d, total=0: D.Box(Fake(), paper(), os.path.join(base, d), 100 * MB, total)
        b = box("甲")
        b.add("", "", esm + "3_ESM.xlsx", "出版社网页", label="Source Data Fig. 1 (XLSX 22 kb)")
        b.add("", "a_MOESM1_ESM.pdf", "https://s3.org/1", "PMC 云端", 120, label="Supplementary Information")
        ok(f"文件名前面加上叫法，分放两个文件夹 {there('甲')}", there("甲") == sorted(["原始数据/Source Data Fig. 1 - 41586_2019_1801_MOESM3_ESM.xlsx", "补充材料/Supplementary Information - a_MOESM1_ESM.pdf"]))
        web["https://b.org/2"] = (120, {})
        b.add("", "other-name.pdf", "https://b.org/2", "Figshare", 120)
        web["https://b.org/3"] = (120, dict(Content_Disposition="attachment; filename=third.pdf"))
        b.add("", "", "https://b.org/3", "出版社网页")
        ok("别的来源里一模一样大的同类文件不再存一份", len(there("甲")) == 2 and "https://b.org/2" not in sent)
        b.add("", "c.pdf", "https://s3.org/4", "PMC 云端", 120)
        b.add("", "c.pdf", "https://s3.org/5", "PMC 云端", 120, sub="x")
        ok("同一个来源里大小碰巧相同的是两个文件，都留着", "补充材料/c.pdf" in there("甲") and "补充材料/x/c.pdf" in there("甲"))
        web.update({"https://s3.org/7": (300, {}, "一"), "https://s3.org/8": (300, {}, "一"), "https://s3.org/9": (300, {}, "二"), "https://z.org/7": (300, {}, "一")})
        n = len(b.rows)
        for i in "789":
            b.add("", f"d{i}.pdf", f"https://s3.org/{i}", "PMC 云端", 300)
        ok("内容一模一样的只留一份，大小一样、内容不同的都留着", [r["name"] for r in b.rows[n:]] == ["d7.pdf", "d9.pdf"] and "补充材料/d8.pdf" not in there("甲"))
        b.of("DOI 10.5281/zenodo.1", "登记里写着这篇论文的 DOI")
        r = b.add("原始数据", "same.pdf", "https://z.org/7", "Zenodo", 300)
        ok(f"数据仓库里和附件一样的那一份：不重复下载，写明它就是哪个附件 {r['state']}", r["state"] == "和「d7.pdf」是同一个文件，没有重复下载" and r["item"] == "DOI 10.5281/zenodo.1" and "https://z.org/7" not in sent)
        b.of()
        web["https://b.org/fake.pdf"] = (150, {}, "")
        keep, Fake.save = Fake.save, lambda s, u, path, *a, **k: (os.makedirs(os.path.dirname(path()), exist_ok=True), open(path(), "wb").close(), ("好", 0))[-1]
        r = b.add("", "fake.pdf", "https://b.org/fake.pdf", "出版社网页")
        Fake.save = keep
        ok(f"下回来的是空文件、网页、报错：不算拿到 {r['state']}", r["state"] == "没下到：空文件" and "补充材料/fake.pdf" not in there("甲"))
        b.add("", "huge.zip", "https://s3.org/huge", "PMC 云端", 101 * MB)
        web["https://s3.org/huge2"] = (100 * MB + 1, {})
        b.add("", "huge2.zip", "https://s3.org/huge2", "PMC 云端")
        ok("单个超过 100MB 的不下，只记链接", [(r["name"], r["state"], r["url"]) for r in b.rows[-2:]] == [("huge.zip", "超过 100MB，没下载", "https://s3.org/huge"), ("huge2.zip", "超过 100MB，没下载", "https://s3.org/huge2")] and "https://s3.org/huge" not in sent)
        b = box("慢")
        b.of("ENA PRJNA1", "正文里写着是这篇论文存的")
        b.add("原始数据", "a.txt", "https://e.org/a", "ENA", 120, "PRJNA1")
        b.t0 -= D.PATIENCE + 1
        L = [b.add("原始数据", f"{i}.txt", f"https://e.org/{i}", "ENA", 120, "PRJNA1") for i in "abc"]
        b.of()
        b.net.doing = {}
        L.append(b.add("补充材料", "d.pdf", "https://e.org/d", "PMC 云端", 130))
        ok(f"进度里的「第几个文件」，每套数据各数各的 {b.net.doing}", list(b.net.doing.values()) == ["期刊附件，第 1 个文件"])
        q = dict(paper(use=True, file="x"), data=b.rows)
        ok(f"一套数据 20 分钟还没收完的先放下，只记一条，不拖住别的；下次接着收，汇报里说一声 {[r['state'] for r in b.rows]}", [r["state"] for r in b.rows] == ["已下载", D.SLOW, "已下载"] and L[2] is None and L[3]["state"] == "已下载" and "https://e.org/b" not in sent and D.retry(q) and not D.retry(dict(q, data=b.rows[:1]))
           and "有 1 篇的原始数据放在很慢的网站上" in R.files_text(dict(opt=dict(data=True, max_mb=100), papers=[q])) and "很慢" not in R.files_text(dict(opt=dict(data=True, max_mb=100), papers=[dict(q, data=b.rows[:1])])))
        b = box("乙")
        for i in range(4):
            b.sum += 90 * MB                            # 假装前面已经下了这么多
            b.add("", f"{i}.xlsx", f"https://s3.org/m{i}", "PMC 云端", 120 + i)
        ok("一篇合计不设上限", len(there("乙")) == 4 and D.collect.__defaults__[:2] == (100 * MB, 0))
        os.makedirs(os.path.join(base, "丙", "补充材料"))
        with open(os.path.join(base, "丙", "补充材料", "a_MOESM4_ESM.xlsx"), "wb") as h:
            h.write(body("a.xlsx", 120))
        n, b = len(sent), box("丙")
        b.add("", "a_MOESM4_ESM.xlsx", "https://s3.org/6", "PMC 云端", 120, label="Source Data")
        ok(f"以前下过的只改名、换文件夹，不重下 {there('丙')}", len(sent) == n and there("丙") == ["原始数据/Source Data - a_MOESM4_ESM.xlsx"] and b.rows[0]["state"] == "已下载")
        web.update({"https://ftp.ebi.ac.uk/a/s.pdf": "连不上", "http://ftp.ebi.ac.uk:80/a/s.pdf": (129, {}), "https://ftp.ebi.ac.uk/a/t.pdf": "连不上", "http://ftp.ebi.ac.uk:80/a/t.pdf": (125, {}), "https://c.org/s": "网页", "https://c.org/u.pdf": "连不上"})
        b = box("丁")
        b.add("", "s.pdf", "https://ftp.ebi.ac.uk/a/s.pdf", "BioStudies", 129)
        b.add("", "t.pdf", "https://ftp.ebi.ac.uk/a/t.pdf", "BioStudies", 129)
        b.add("", "", "https://c.org/s", "出版社网页", label="Supplementary")
        b.add("", "u.pdf", "https://c.org/u.pdf", "PMC 云端")
        ok(f"EBI 的加密连接不通就走 http，大小不对的不收；网页上的链接点开还是网页的不记 {b.rows}", there("丁") == ["补充材料/s.pdf"] and [r["state"] for r in b.rows] == ["已下载", "没下到：没下完整", "没下到：连不上"])
        b = box("戊")
        repos.suite(b, "PXD000001", [("b.raw", 90 * MB, "https://p.org/b"), ("a.xlsx", 120, "https://p.org/a"), ("c.raw", 200 * MB, "https://p.org/c")] + [(f"r{i}.raw", 99 * MB, f"https://p.org/r{i}") for i in range(30)], "PRIDE", "https://p.org/")
        ok(f"成套的原始数据：轻的先下，一套最多 2GB，剩下的合成一条链接 {b.rows[-1]['state']}", there("戊")[0] == "原始数据/PXD000001/a.xlsx" and len(there("戊")) == 21 and b.rows[-1]["state"].startswith("另有 12 个文件没下载"))

        b = box("己" * 10)
        f = [b.fit("原始数据", "", n, t, u) for n, t, u in (("41586_MOESM3_ESM.xlsx", "表 1", "a"), ("中" * 100 + ".xlsx", "", "b"), ("a_MOESM1_ESM.pdf", "补充材料的说明" * 30, "c"), ("mmc1.pdf", "Table S1. " + "Primers " * 60, "d"))]
        n = [os.path.basename(x) for x in f]
        ok("网站上就叫 a.pdf.pdf 的，存成 a.pdf", os.path.basename(b.fit("补充材料", "", "a.pdf.pdf")) == "a.pdf" and os.path.basename(b.fit("补充材料", "", "a.tar.gz")) == "a.tar.gz")
        ok(f"附件的名字：短叫法照样加；苹果电脑、Linux 上一个名字最多 255 个字节，整个路径不超过 Windows 的上限 {n[0]}", n[0] == "表 1 - 41586_MOESM3_ESM.xlsx" and all(len(x.encode()) <= 245 for x in n) and all(len(os.path.abspath(x)) <= 248 for x in f) and n[1].endswith(".xlsx") and "~" in n[1] and n[2].startswith("补充材料的说明") and n[2].endswith(" - a_MOESM1_ESM.pdf") and n[3].startswith("Table S1. Primers") and n[3].endswith(" - mmc1.pdf"))

        real = D.pmc, D.journal, D.figshare, D.venue
        try:
            def notes(text, why, rows=0, full=False, doi="10.1038/s1"):
                p = paper(doi=doi)
                D.pmc = lambda bx, n, q: [bx.note("补充材料", "x.pdf", 1, "u", "已下载", "PMC 云端", path="x.pdf") for _ in range(rows)] and full or full
                D.journal, D.figshare, D.venue = lambda *a: why, lambda *a: None, lambda *a: None
                D.supplements(D.Box(None, p, base, MB, 0, None, text), None, p, text)
                return p.get("supp_why"), p.get("supp_url"), p.get("supp_note", ""), D.retry(p)
            a = notes("Supplementary Information is available", "网站暂时打不开")
            ok(f"网站打不开、正文提到有附件：写明原因和网址，下次再试 {a}", a[:2] == ("网站这会儿打不开", "https://doi.org/10.1038/s1") and a[2].startswith("附件没有下载到") and a[3])
            a = notes("Supplementary Materials", "要人机验证", doi="10.1126/science.a")
            ok(f"要过人机验证的：给出能直接看到附件的网址，不反复试 {a}", a[:2] == ("网站要过人机验证", "https://www.science.org/doi/10.1126/science.a#supplementary-materials") and not a[3])
            ok("只发在 arXiv 上的不报", notes("Supplementary Material", "", doi="10.48550/arxiv.2501.1")[0] is None)
            ok("网页打开了、上面没有附件：正文点了名（图 S1）或者写明附件在哪里下的才报；没提到附件的不报", all(notes(x, "")[0] == "脚本没有找到下载地址" for x in ("see Figure S1", "Supporting Information is available free of charge at https://a.org")) and notes("Supporting Information", "")[0] is None and notes("see Figure S1", "要人机验证")[0] and notes("plain text", "要人机验证")[0] is None)
            ok("附图就印在正文后面的，不说缺附件", notes("see Figure S1 and Table S1\nReferences\n1. x\nFigure S1. Growth\nTable S1. Primers", "要人机验证")[0] is None and notes("see Figure S1 and Movie S1\nReferences\n1. x\nFigure S1. Growth", "要人机验证")[0])
            ok("别的附件拿到了、只差 Source Data 的，也说明", notes("Supplementary Information. Source data are provided", "网站暂时打不开", 1)[2].startswith("Source Data 没有下载到") and notes("Supplementary Information", "网站暂时打不开", 1)[0] is None)
            ok("网站说请求太多、正歇着的：是当时没连上，这一趟里会再试", notes("Supplementary Information is available", "a.org 暂时停用到 00:17（它说请求太多）")[0] == "当时连不上")
            hit, one = [], [("Supplementary Table 1", "x1.xlsx"), ("", "x2.mp4")]

            def twice(text, L=one):
                """作者手稿的附件拿到以后，还去不去出版社。"""
                hit.clear()
                D.pmc = lambda bx, n, q: [bx.note("补充材料", b, 1, "u", "已下载", "PMC 云端", path=b, label=a) for a, b in L] and False
                D.journal = lambda *a: hit.append(1) or ""
                D.supplements(D.Box(None, p, base, MB, 0, None, text), None, p, text)
                return len(hit)
            p, D.figshare, D.venue = paper(doi="10.1016/j.cels.1"), lambda *a: None, lambda *a: None
            ok("作者手稿的附件和正文对得上、一样不缺的，不再从出版社下一套一样的；少了的、差 Source Data 的、正文没点名的，都还要去看", [twice(x) for x in ("Table S1, Movie S1", "Table S1, Movie S1, Data S1", "Table S1, Movie S1. Source data are provided", "Supplementary Information")] == [0, 1, 1, 1])
            f, seen, real2 = os.path.join(base, "引用.pdf"), {}, (D.gather, D.clues.links)
            pdf(f, [FILL])
            for x in ("GSE9/a.bed", "GSE9/b.bed", "z.csv", "mmc1.pdf"):
                os.makedirs(os.path.dirname(os.path.join(base, "原始数据", x)), exist_ok=True)
                open(os.path.join(base, "原始数据", x), "w").close()
            q = paper(doi="10.1016/j.cels.1", n=7, cited=12, file=f, data=[dict(path=os.path.join("原始数据", *x.split("/")), src=s) for x, s in (("GSE9/a.bed", "GEO"), ("GSE9/b.bed", "GEO"), ("z.csv", "Zenodo"), ("gone.csv", "Zenodo"), ("mmc1.pdf", "出版社（Elsevier）"))])
            net = types.SimpleNamespace(json=lambda *a, **k: None, text=lambda *a, **k: ("", "连不上"), request=lambda *a, **k: None, dead=lambda u: "", save=lambda *a, **k: ("失败", "连不上"), doing={7: "x"})
            try:
                D.pmc, D.gather, D.clues.links = lambda *a: True, lambda bx, n, t, F, w, **k: seen.update(F), lambda f: ["https://github.com/calico/borzoi", "https://github.com/calico/borzoi-paper", "https://github.com/a/2021-Rossi_Nature"]
                rows = D.collect(net, q, ["Reads were downloaded from GEO (GSE30198). See https://github.com/calico/borzoi107, https://github.com/calico/borzoi-paper108, https://github.com/a/2021-Rossi_Na-705 and https://github.com/b/other2"], base, back={})
            finally:
                D.gather, D.clues.links = real2
            ok(f"收完附件，论文被引次数还在，别人的数据另外记；进度里的「正在收什么」撤掉 {q.get('theirs')}", q["cited"] == 12 and q["theirs"] == ["GEO GSE30198"] and net.doing == {})
            ok(f"以前收过、这次没认定是这篇的：文件不删，在 info.txt 里说一声；期刊附件换了个来源拿的，以前那一套照样记着 {q.get('stale')}", [os.path.basename(r["path"]) for r in rows if r.get("path")] == ["mmc1.pdf"] and q["stale"] == [os.path.join("原始数据", "GSE9"), os.path.join("原始数据", "z.csv")] and os.path.exists(os.path.join(base, "原始数据", "GSE9", "a.bed")))
            ok(f"正文里断了行的、粘着序号的仓库名字，用链接里完整的那个 {seen.get('仓库')}", sorted(seen["仓库"]) == ["github:a/2021-Rossi_Nature", "github:b/other2", "github:calico/borzoi", "github:calico/borzoi-paper"])
            ok("PMC 有整套附件的，不再去看出版社", notes("Supplementary Information", "网站暂时打不开", 1, True)[0] is None and notes("Supplementary Information", "网站暂时打不开", 0, True)[0] == "网站这会儿打不开")
        finally:
            D.pmc, D.journal, D.figshare, D.venue = real
        net = types.SimpleNamespace(json=lambda u, q, **k: dict(data=[dict(id="10.3886/E1", attributes=dict(titles=[dict(title="Replication data for: A Test of Protein Folding in Small Cells Under Pressure")], creators=[dict(name=x) for x in w], relatedIdentifiers=[])) for w in (["Wang, Li", "Chen, Bo"],)]))
        ok("复现数据的题目里写着论文题目、作者也对得上的才算", D.reverse(net, [paper()]) == {"10.1000/test.1": ["10.3886/e1"]} and D.reverse(net, [paper(authors=["Li Wang", "Q Y", "Z W"])]) == {"10.1000/test.1": []} and D.reverse(net, [paper(title="Folding")]) == {"10.1000/test.1": []})

        S = dict(opt=dict(data=True, max_mb=100, paper_mb=0), papers=[paper(use=True, file="x", supp_url="u", supp_why="网站要过人机验证", supp_note="n", data=[dict(kind="原始数据", state="已下载", size=5), dict(kind="补充材料", state="超过 100MB，没下载", size=5)]),
                                                                     paper(use=True, file="x", supp_url="u", supp_why="网站这会儿打不开")])
        a = R.short(S)
        ok(f"汇报里说清几篇的附件没拿到、为什么、怎么办 {a}", "有 2 篇论文的附件" in a and "网站要过人机验证 1 篇" in a and "接着下载" in a and R.short(dict(S, papers=[])) == "" and "接着下载" not in R.short(dict(S, papers=S["papers"][:1])))
        ok("汇报里的上限和实际一致", "单个文件超过 100MB）" in R.files_text(S) and "合计" not in R.files_text(S) and R.annexes(S["papers"][0]) == "原始数据 1 个")
        ns = lambda **k: argparse.Namespace(**dict(dict(plan="4", main=False, no_data=False, max_mb=None, paper_mb=None), **k))
        cap = lambda a, w=None: [run.options(a, w)[k] for k in ("max_mb", "paper_mb")]
        ok("上限：默认单个 100MB、合计不限；旧文件夹里的旧默认值换成新的，用户自己定的照旧", cap(ns()) == [100, 0] and cap(ns(), dict(max_mb=50, paper_mb=100)) == [100, 0] and cap(ns(), dict(max_mb=30, paper_mb=100)) == [30, 100] and cap(ns(max_mb=50, paper_mb=100)) == [50, 100]
           and cap(ns(), run.options(ns(max_mb=50, paper_mb=100))) == [50, 100])

        f, n, real = os.path.join(base, "原.pdf"), [], D.collect
        pdf(f, [FILL])
        P = [dict(paper(n=i, year=2020, date="2020", status="确认", why="", role=["第一作者"], maybe=False, ncorr=1, tier=1, units=["U"]), file=f, ver="正式版", got_data=g, use=True) for i, g in enumerate((True, D.VER, None), 1)]
        J = run.Job(base, dict(who=dict(kind="person", zh="", en=["A B"], name="某人", ids=["A1"]), opt=dict(role="all", tier=4, data=True, max_mb=100, paper_mb=0), papers=P, other=[], miss=[]), None)
        J.put, J.note, J.save, J.F = lambda p: None, lambda p: None, lambda: None, types.SimpleNamespace(RANK=J.F.RANK, TEMP=J.F.TEMP, by_hand=lambda p: None)
        try:
            D.collect = lambda net, p, *a: n.append((p["n"], a[2:4])) or p.update(supp_why="网站这会儿打不开" if p["n"] == 3 else None) or []
            for p in P:
                J.one(p)
            ok("附件网页当时没连上的，这一趟里就再试；网站不让进的留到下次", J.lost(dict(supp_why="当时连不上")) and not J.lost(P[2]) and J.lost(dict(data=[dict(state="没下到：连不上")])))
            ok(f"以前的版本收过的附件，按新办法再收一遍；这一版收过的不再收；网站打不开的下次再试 {n}", n == [(1, (100 * MB, 0)), (3, (100 * MB, 0))] and [p["got_data"] for p in P] == [D.VER, D.VER, None])
        finally:
            D.collect = real
    finally:
        shutil.rmtree(base, ignore_errors=True)

    net, f = Net(cache=False), os.path.join(tempfile.gettempdir(), f"附件自检{os.getpid()}.xlsx")
    out = [b"x" * 9]
    net._pause = lambda *a: None
    net.s.request = lambda m, u, **k: types.SimpleNamespace(status_code=200, ok=True, url=u, headers={"Content-Length": "9", "Content-Type": "text/html" if u.endswith("h") else "x/y"}, iter_content=lambda n: iter(out), close=lambda: None)
    try:
        ok("存到哪里可以等网站回应以后再定；手上已有的不下", net.save("https://a.org/1", lambda r: f, 100) == ("好", 9) and os.path.getsize(f) == 9 and net.save("https://a.org/1", lambda r: f, 100, same=lambda n, r: n == 9) == ("重复", 9) and net.save("https://a.org/1", lambda r: f, 5) == ("太大", 9))
        out[0] = b"\xef\xbb\xbf\n<head>x"
        ok("开头带空行、不写 doctype 的也认得出是网页", net.save("https://a.org/h", lambda r: f + "x", 100)[0] == "网页" and not os.path.exists(f + "x"))
    finally:
        if os.path.exists(f):
            os.remove(f)


def naming_():
    """文件夹和 PDF 起名：发表时间_期刊_题目；放不下时先截短题目；撤稿、更正打标记；拿不准的日期不写。"""
    import naming as N
    p = dict(title="AI-driven pilot platforms and computational pharmaceutics", journal="Physical Review Letters", date="2026-03-04", year=2026, is_pre=False)
    ok("文件夹：发表时间_期刊名字_论文名字；正文：发表时间_论文名字", N.folder(p, 201) == "2026-03-04_Physical Review Letters_AI-driven pilot platforms and computational pharmaceutics" and N.pdf(p, 120) == "2026-03-04_AI-driven pilot platforms and computational pharmaceutics.pdf")
    a, b = N.folder(p, 120), N.folder(dict(p, title=p["title"] * 5), 201)
    ok(f"放不下时：发表时间和期刊名字完整，论文名字截短 {a}", a.startswith("2026-03-04_Physical Review Letters_AI-driven") and len(a) <= 120 - N.SPARE + 1 and b.startswith("2026-03-04_Physical Review Letters_AI-driven") and len(b) + len(N.pdf(dict(p, title=p["title"] * 5), 201 - len(b))) <= 201)
    zh = dict(p, title="中国经济增长的来源" * 20, journal="经济研究")
    L = [N.brief(x) for x in ("Proceedings of the 40th International Conference on Machine Learning", "2016 IEEE Conference on Computer Vision and Pattern Recognition (CVPR)", "Medical Image Computing and Computer-Assisted Intervention – MICCAI 2015",
                              "Proceedings of the National Academy of Sciences of the United States of America", "Physical Review Letters", "刊" * 80, "a" + " –" * 40 + " b" * 40)]
    ok(f"会议名太长：先去掉 Proceedings of the，末尾的缩写留着，不留半截的 of the；期刊名不去 {L}", L[:5] == ["40th International Conference on Machine Learning", "2016 IEEE Conference on Computer Vision and Pattern (CVPR)", "Medical Image Computing and Computer-Assisted – MICCAI 2015",
                                                                                                                       "Proceedings of the National Academy of Sciences", "Physical Review Letters"] and L[5] == "刊" * 60 and all(len(x) <= 60 for x in L))
    x = dict(kind="conference-paper", journal="HAL", is_pre=False, title="T", year=2011)
    ok("论文集的名字写的是网址的，不用它；文件夹名用截短了的", N.journal(dict(x, book="https://a.de/")) == "HAL" and N.folder(dict(x, book="Proceedings of the 40th International Conference on Machine Learning"), 201) == "2011_40th International Conference on Machine Learning_T")
    ok("苹果电脑、Linux 上一个名字最多 255 个字节，一个汉字占 3 个", all(len(x.encode()) <= 245 for x in (N.folder(zh, 201), N.pdf(zh, 201), N.folder(dict(zh, journal="刊" * 80, news=dict(out=True)), 201))))
    x = [N.day(dict(date=d, year=2020)) for d in ("2020-05-06", "2020-05-01", "2020-01-01", "")] + [N.day(dict(date="", year=None)), N.day(dict(day="2020-01-01", date="2020-01-01"))]
    ok(f"论文库把不知道的月、日都填成 1：不当真；核验查准了的才用 {x}", x == ["2020-05-06", "2020-05", "2020", "2020", "时间不详", "2020-01-01"])
    x = [N.settle(*a) for a in (([2011, 6, 3], "2010-12-02"), ([2024, 5], "2024-05-01", "2024-02-13"), ([2005], "2005-01-01"), ([2005, 3], "2005-03-01"), ([], "2005-03-01"), ([2020, 1, 1], "2020-01-01"), ([2019, 10, 24], "2016-01-02"))]
    ok(f"几个库的发表时间：挑最早、最完整的 {x}", x == ["2010-12-02", "2024-02-13", "2005", "2005-03", "2005-03", "2020-01-01", "2019-10-24"])
    j = lambda s, **k: N.journal(dict(journal=s, is_pre=False, **k))
    ok("期刊名字：论文库写重了的去掉一半，预印本去掉后面的括号，Crossref 的写法优先", j("Physical review. D. Particles, fields/Physical review. D, Particles, fields") == "Physical review. D. Particles, fields" and j("Physica E (Low-dimensional)") == "Physica E (Low-dimensional)" and j("x", jname="Physical Review D") == "Physical Review D"
       and N.journal(dict(journal="arXiv (Cornell University)", is_pre=True)) == "arXiv" and j("Energy/Environment") == "Energy/Environment")
    n = lambda *k, **m: dict(p, news=dict(out=False, when="2026-12-29", items=[dict(kind=x) for x in k], **m), file="x", ver="正式版")
    r = dict(n("撤稿", "更正"), ver="预印本")
    r["news"]["out"] = True
    ok("标记：撤稿的不再标更正；关注声明、更正、手上是预印本的各有各的标记", [N.tags(x) for x in (n(), n("更正"), n("关注声明", "更正"), n("评论", "补充说明"), n("部分撤回"), r, dict(n(), ver="预印本"), dict(n(), ver="预印本", is_pre=True))] == [[], ["CORRECTED"], ["EoC", "CORRECTED"], [], ["CORRECTED"], ["RETRACTED", "Preprint≠VoR"], ["Preprint≠VoR"], []])
    ok("PDF 名字带标记和核验日期，撤稿的文件夹也带；没有标记的不加", N.pdf(r, 150).startswith("[RETRACTED][Preprint≠VoR][核验2026-12-29]2026-03-04_AI") and N.folder(r, 201).startswith("[RETRACTED]2026-03-04_Phys") and N.folder(n("更正"), 201).startswith("2026") and N.pdf(n(), 150).startswith("2026"))


def verify():
    """撤稿、更正、评论和回复：Crossref 和 PubMed 说的合到一起；别的期刊上的新闻不收；撤稿又恢复了的不算撤稿；没查成的不说没有。"""
    import shutil, types, notice as V
    a, q, s = dict(title="A Bacterium That Can Grow by Using Arsenic Instead of Phosphorus"), dict(title="Quantum Time Crystals"), dict(title="Structure of the human voltage-gated sodium channel Nav1.4 in complex with β1")
    bad = [t for p, t, w in ((a, "Response to Comments on “A Bacterium That Can Grow Using Arsenic Instead of Phosphorus”", 1), (a, 'Comment on "A bacterium that can grow by using arsenic instead of phosphorus".', 1), (q, "Comment on “Quantum Time Crystals”", 1), (q, "Comment on “Quantum Time Crystals and Interacting Gauge Theories in Atomic Bose-Einstein Condensates”", 0),
                             (q, "Erratum: Quantum Time Crystals [Phys. Rev. Lett. 109, 160401 (2012)]", 1), (q, "Comment on “Space-Time Crystals of Trapped Ions”", 0), (s, "Author Correction: Structure of the human voltage-gated sodium channel Nav1.4 in complex with β1", 1), (s, "Correction for Pan et al., Structure of the human voltage-gated sodium channel Nav1.4 in complex with β1", 1),
                             (s, "Reply to: Structure of the human voltage-gated sodium channel Nav1.4 in complex with β1", 1), (s, "Structure of the human voltage-gated calcium channel Cav1.1 in complex with β1", 0), (q, "Wilczek Reply:", 0), (s, "Retraction notice to: Structure of the human voltage-gated sodium channel Nav1.4 in complex with β1 [Cell 1 (2) 3-4]", 1)) if V.told(p, t) != bool(w)]
    ok(f"通知的题目里写的是不是这一篇 {bad}", not bad)
    ok("通知的种类", [V.kind(x) for x in ("retraction", "partial_retraction", "withdrawal", "removal", "expression_of_concern", "Erratum in", "corrigendum", "correction", "addendum", "reinstatement", "Retraction in", "new_edition", "")] == ["撤稿", "部分撤回", "撤稿", "撤稿", "关注声明", "更正", "更正", "更正", "补充说明", "恢复", "撤稿", "", ""])

    P = [dict(paper(n=i, doi=f"10.1000/{x}", title=a["title"] if i == 1 else f"Slow growth of crystal number {i} in quiet water", date="2011-06-03", year=2011, pmid="", issn=[], journal="J")) for i, x in enumerate("abcd", 1)]
    up = lambda d, t, y: {"DOI": d, "type": t, "updated": {"date-parts": [[y, 7, 24]]}}
    C = {"10.1000/a": {"DOI": "10.1000/A", "title": [a["title"]], "container-title": ["Science"], "published": {"date-parts": [[2011, 6, 3]]}, "published-online": {"date-parts": [[2010, 12, 2]]}, "updated-by": [up("10.1000/r", "retraction", 2025), up("10.1000/e", "expression_of_concern", 2024)]},
         "10.1000/b": {"DOI": "10.1000/b", "title": ["x"], "updated-by": [up("10.1000/r2", "retraction", 2019), up("10.1000/i2", "reinstatement", 2020)]}, "10.1000/r": {"DOI": "10.1000/r", "title": ["Editorial Retraction"]}}
    J = lambda i: {"journal": {"issn": i}}
    M = [dict(doi="10.1000/a", pmid="1", journalInfo=J("0036-8075"), firstPublicationDate="2010-12-02", pubTypeList=dict(pubType=["Retracted Publication"]),
              commentCorrectionList=dict(commentCorrection=[dict(type="Retraction in", id="4", reference="Science. 2025. doi: 10.1000/r"), dict(type="Comment in", id="2"), dict(type="Comment in", id="3")])),
         dict(pmid="2", doi="10.1000/c1", title='Comment on "A bacterium that can grow by using arsenic instead of phosphorus".', journalInfo=J("0036-8075"), firstPublicationDate="2011-05-27"),
         dict(pmid="3", doi="10.1000/n1", title="Comment on: Arsenic life claims questioned", journalInfo=J("0028-0836"), firstPublicationDate="2011-01-01"), dict(pmid="4", doi="10.1000/r", title="Editorial Retraction", journalInfo=J("0036-8075"), firstPublicationDate="2025-07-24")]
    down = [False]

    def js(u, q=None, **k):
        if down[0]:
            return None
        if "crossref" in u:
            return {"message": {"items": [v for d, v in C.items() if "doi:" + d in q.get("filter", "").split(",")]}}
        return {"resultList": {"result": [x for x in M if f'"{x["doi"]}"' in q["query"] or f"EXT_ID:{x['pmid']}" in q["query"]]}}
    net = types.SimpleNamespace(json=js, broke="", quota=None)
    V.look(net, P[:3])
    N = [p["news"] for p in P[:3]]
    ok(f"撤稿：两个库说的合成一条；同一本期刊的评论收，别的期刊的新闻不收 {[(i['kind'], i['doi']) for i in N[0]['items']]}", N[0]["out"] and [(i["kind"], i["doi"]) for i in N[0]["items"]] == [("撤稿", "10.1000/r"), ("关注声明", "10.1000/e"), ("评论", "10.1000/c1")] and set(N[0]["items"][0]["by"]) == {"Crossref", "PubMed"} and N[0]["by"] == ["Crossref", "PubMed"])
    ok("发表时间用最早的那个，刊名用 Crossref 的", P[0]["day"] == "2010-12-02" and P[0]["jname"] == "Science")
    ok("撤稿以后又恢复的，不算撤稿", not N[1]["out"] and {i["kind"] for i in N[1]["items"]} == {"撤稿", "恢复"})
    I = {}
    for a in (("更正", "", "77", "Erratum"), ("更正", "10.1000/x7", "77"), ("撤稿", "10.1000/X7")):
        V.add(I, *a)
    ok(f"同一份通知，一个库只写了 PubMed 编号、一个库写了 DOI：合成一条，按更重的那种算 {I}", len(I) == 1 and [(i["kind"], i["doi"], i["pmid"], i["title"]) for i in I.values()] == [("撤稿", "10.1000/x7", "77", "Erratum")])
    ok("两个库里都没有的：写明查过、什么时候查的", N[2]["when"] and not N[2]["items"] and not N[2]["out"] and not N[2]["miss"])
    down[0] = True
    V.look(net, P[3:])
    ok("没连上：不能说没有撤稿", not P[3].get("news"))
    down[0], done = False, []
    K = V.Check(net, P, size=2)
    for p in P:
        K.wait(p, 20)
        done.append(bool(p.get("news")))
    ok("后台分批核验：等到自己那一批就行", done == [True] * 4)

    d = tempfile.mkdtemp()
    try:
        note = ["Editorial Retraction\nhttps://doi.org/10.1000/r\nWe are retracting the paper."]

        def save(u, f, limit, **k):
            if "10.1000/e" in u:
                return "失败", "要人机验证"
            pdf(f, note if "10.1000/r" in u else ["Another story about rivers"])
            return "好", 1
        import fetch
        keep = fetch.s3_list, fetch.publisher, fetch.meta
        fetch.s3_list, fetch.publisher, fetch.meta = (lambda *x: []), (lambda *x, **k: ""), (lambda *x: {})
        try:
            n = V.fetch_all(types.SimpleNamespace(json=lambda *x, **k: None, save=save), P[0], d, d)
        finally:
            fetch.s3_list, fetch.publisher, fetch.meta = keep
        I = P[0]["news"]["items"]
        ok(f"撤回通知下载到同一个文件夹，下不到的写明原因 {os.listdir(d)}", n == 1 and os.listdir(d) == ["撤回通知_2025-07-24_Editorial Retraction.pdf"] and I[0]["file"] == os.listdir(d)[0] and "要人机验证" in I[1]["state"] and "file" not in I[1] and "不是这份通知" in I[2]["state"])
        b, e = os.path.join(d, "回复"), os.path.join(d, "原文")
        os.makedirs(b), os.makedirs(e)
        pdf(os.path.join(b, "r.pdf"), note)
        q = [dict(paper(n=1, doi="10.1000/o"), dir=e, file="o.pdf", news=dict(items=[dict(kind="回复", doi="10.1000/y", pmid="", title="A reply to the critics of slow growth", date="2012-01-02", by=["Crossref"]), dict(kind="更正", doi="10.1000/z", pmid="", title="", date="", by=[])])),
             dict(paper(n=2, doi="10.1000/y"), dir=b, file="r.pdf", news=dict(items=[]))]
        L = V.share(q, lambda p: p["dir"])
        ok(f"回复质疑的文章就是这个人自己的另一篇、已经下好了：复制一份过来 {os.listdir(e)}", [p["n"] for p in L] == [1] and os.listdir(e) == ["回复_2012-01-02_A reply to the critics of slow growth.pdf"] and q[0]["news"]["items"][0]["state"] == "已下载" and not q[0]["news"]["items"][1].get("file"))
        import data, run
        p = dict(paper(n=7, status="确认", why="", role=["第一作者"], maybe=False, ncorr=1, tier=1, units=["U"]), file=os.path.join(b, "r.pdf"), ver="正式版", got_data=data.VER, use=True, news=P[0]["news"])
        J, n, keep = run.Job(d, dict(who=dict(kind="person", zh="", en=["A B"], name="某人", ids=["A1"]), opt=dict(role="all", tier=4, data=True, max_mb=100, paper_mb=0), papers=[p], other=[], miss=[]), net), [], (V.fetch_all, V.look)
        J.put, J.note, J.save, J.F = lambda p: None, lambda p: None, lambda: None, types.SimpleNamespace(RANK=J.F.RANK, TEMP=J.F.TEMP, by_hand=lambda p: None)
        try:
            V.look, V.fetch_all = (lambda net, L, o: n.append("核验")), (lambda net, p, *a: n.append("下通知"))
            J.one(p)
            p["news"] = dict(p["news"], when="2001-01-01")
            J.one(p)
        finally:
            V.fetch_all, V.look = keep
        ok(f"每下一篇就核验、把通知下到同一个文件夹；今天核验过的不重复查 {n}", n == ["下通知", "核验", "下通知"])
        ok("不相干的 PDF 不当成通知", V.sure(note, I[0], P[0]) and not V.sure(["Another story about rivers"], I[0], P[0]) and not V.sure([], I[0], P[0]))
    finally:
        shutil.rmtree(d, ignore_errors=True)
    import report as R
    P[0].update(ver="正式版", file="x")
    t = "\n".join(R.check_lines(P[0]))
    ok("info.txt 写明标记、核验日期、每份通知的链接和下到了没有", "[RETRACTED]" in t and "核验日期：" in t and R.CAUTION in t and "已下载：撤回通知_2025-07-24" in t and "https://doi.org/10.1000/e" in t and R.CAUTION in "\n".join(R.check_lines(paper())) and "没有查成" in "\n".join(R.check_lines(paper())))
    ok("给用户的话里说清几篇撤稿、几份通知 " + R.checked(P), f"1 篇已经被撤稿（{R.cut(P[0]['title'], 70)}）" in R.checked(P) and "4 篇已经被撤稿，" in R.checked([P[0]] * 4) and "下载了 1 份" in R.checked(P) and R.CAUTION in R.checked(P) and R.checked(P[2:3]) == "" and "还没有查过" in R.checked([paper()]) and not R.checked([]))
    x, y = dict(P[0], file=""), dict(P[2], file="x")
    ok("没下载到的论文里有撤稿、更正的，也要说；不说成 PDF 加了标记 " + R.checked([y], [x]), f"核验：没有下载到的论文里，1 篇已经被撤稿（{R.cut(x['title'], 70)}）。" in R.checked([y], [x]) and "加了标记" not in R.checked([y], [x]) and "加了标记；没有下载到的论文里，1 篇已经被撤稿" in R.checked([P[0]], [x])
       and "没有下载到的论文里，1 篇已经被撤稿" in R.checked([], [x]) and R.checked([y], [y]) == "" and not R.checked([], [y]))


def belongs():
    """附件和论文对得上号；分清哪些数据、代码是这篇论文自己的。"""
    import io, re, shutil, zipfile, clues as C, data as D, pdfcheck, repos as G, report as R
    x = C.items("see Supplementary Figs. 1–3 and 5, Table S1 and S2, Supplementary Data 1-2, Movie S1, Extended Data Fig. 2, Fig. 3, Table 2, Additional file 3, supplementary Table S4, Supplementary Note 1, data 5 times")
    ok(f"正文里提到的附件条目：正文自己的图和表不算 {x}", x == {"Fig.": {1, 2, 3, 5}, "Table": {1, 2, 4}, "Data": {1, 2}, "Movie": {1}, "File": {3}, "Note": {1}})
    T = C.tally("Supplementary Table 1–4, Supplementary Data 1, Supplementary Data 2, Supplementary Movie 1, Fig. S3", [("41467_MOESM1_ESM.pdf", "Supplementary Information", "", "Supplementary Table 1. a\nSupplementary Table 2. b\nTable S3 c\nFigure S3 d"), ("x.xlsx", "Supplementary Data 1", "", "")])
    T = {(k, i): f for k, n, f in T for i in n}
    ok(f"每个条目在哪个文件里；哪里都没有的照实写 {T}", T[("Data", 1)] == "x.xlsx" and T[("Table", 2)] == "41467_MOESM1_ESM.pdf" and not T[("Table", 4)] and not T[("Data", 2)] and not T[("Movie", 1)])
    t = "see Figure S1.\nReferences\n1. x\nFigure S1. Growth of crystals\nabc as shown in\nFigure S2. The next part\nTable S2\nPrimers used\nFigs. S5 to S9\n"
    ok(f"印在正文后面的附图、附表认得出；一句话里提到的、只是列个名单的不算 {C.printed(t)}", C.printed(t) == {"Fig.": {1}, "Table": {2}} and C.tally(t, [])[0] == ("Table", {2}, C.HERE) and not C.printed("Figure S1. Listed title\nReferences\n1. x") and not C.printed("References\n1. x\nFigure 1. Main\nTable 2. Main"))
    x = C.items("Supplementary Table S2 of An et al. [51] and Supplementary Table S10 of Yuen et al. The insertions are listed in Data S2 of that paper. Table S1 and the coordinates are listed in Data S3 of the original study. Table S4 in Supplementary Information, Table S5 of the main text")
    ok(f"说的是别人论文的附件，不算这一篇的 {x}", x == {"Table": {4, 5}})
    x = C.captions("Supplementary Figure 1 | abc\nTable S3. xx\n  Fig. S2: yy\nsee Table S9\nRelated to \nFigures 2, 5, and STAR Methods\nas in\nFigure 7. x\nFigures 8 (left) and 9 show\nFigs. 4 A and B")
    ok(f"附件里的图题：「Figures 2, 5, and …」和接在半句话后面的不是 {x}", x == {"Fig.": {1, 2}, "Table": {3}})
    g = set()
    T = {(k, i): f for k, n, f in C.tally("Table S1, Table S2, Movie S1–S2, Data S1, Fig. S1", [("mmc1.pdf", "", "", ""), ("mmc10.xlsx", "", "", "x"), ("mmc2.xlsx", "", "", "y"), ("mmc3.mp4", "", "", ""), ("mmc4.mp4", "", "", ""), ("mmc6.pdf", "", "", "Data S1: the sequences")], g) for i in n}
    ok(f"文件上没写是哪一个、个数正好对得上的，按先后顺序对，并且记下是推断的；打开第一行写着的直接认 {T} {g}", T == {("Table", 1): "mmc2.xlsx", ("Table", 2): "mmc10.xlsx", ("Movie", 1): "mmc3.mp4", ("Movie", 2): "mmc4.mp4", ("Data", 1): "mmc6.pdf", ("Fig.", 1): ""} and g == {"mmc2.xlsx", "mmc10.xlsx", "mmc3.mp4", "mmc4.mp4"})
    g = set()
    ok("个数对不上的不瞎猜；叫法已经写明的不拿去猜", not any(f for _, _, f in C.tally("Table S1, Table S2, Table S3", [("mmc2.xlsx", "", "", ""), ("mmc3.xlsx", "", "", "")], g)) and not any(f for _, _, f in C.tally("Movie S2", [("a.mp4", "", "", "")], g)) and not any(f for k, _, f in C.tally("Table S1", [("a.xlsx", "Supplementary Data 1", "", "")], g)) and not g)
    ok("Source Data、审稿意见、「附加文件说明」都不是附图本身；没写几号的「Supplementary Tables」就是全部", C.tally("Supplementary Fig. 6", [("a.xlsx", "Source Data Fig. 6", "", "Supplementary Figure 6. x"), ("b.pdf", "Peer Review File", "", "Supplementary Figure 6. x"), ("c.pdf", "Description of Additional Supplementary Files", "", "Supplementary Figure 6. x")]) == [("Fig.", {6}, "")]
       and C.tally("Table S1, Table S2, Fig. S1", [("supplementaltables.pdf", "", "", "")]) == [("Table", {1, 2}, "supplementaltables.pdf"), ("Fig.", {1}, "")])
    t = "Data availability\nThe reads are deposited in the GEO database under GSE1.\nReferences\n1. x\nCorresponding author(s):\nA B\nReporting Summary\nNature Portfolio wishes to improve the reproducibility of the work that we publish. See Supplementary Table 3."
    ok("Nature 的《报告摘要》表格不当正文；正文里没有数据声明的才留着看", "Table 3" not in C.core(t) and "A B" not in C.core(t) and "GSE1" in C.core(t) and C.core(t.replace("Data availability", "Results")) == t.replace("Data availability", "Results") and C.core("abc") == "abc")
    ok("文件名和工作表里写着对应正文哪张图", C.parts(["Source Data Fig. 1", "Fig 2a", "Fig 2b", "Extended Data Fig. 3"]) == "正文图 1、2、扩展数据图 3" and not C.parts(["readme.txt"]))
    s = C.statement("Methods\nfoo\nData availability\nThe RNA-seq data have been deposited in GEO under GSE12345. Code is at https://github.com/a/\nb.\nAcknowledgements\nWe thank")
    ok(f"把数据声明的原文抄下来 {s}", "GSE12345" in str(s) and "We thank" not in str(s) and "foo" not in str(s))

    text = """Data availability. Maps are in EMDB under EMD-12345 and PDB code 7ABC; reads in GEO GSE123456; Zenodo 10.5281/zenodo.12345. BioProject PRJNA123456, MSV000081234, phs000424.v8.p2, S-BIAD144, OpenNeuro (ds000117), DANDI:000020, NCT01234567, ChiCTR2000029308.
https://github.com/deep-\nmind/alphafold/tree/v2.0. https://gitlab.com/group/sub/proj/-/tree/main, https://huggingface.co/datasets/a/b, https://huggingface.co/papers/123.4, https://pan.baidu.com/s/1abcDEF_9 (code: ab12), https://figshare.com/articles/dataset/Some_title/1234567/2, osf.io/ezcuj, doi:10.18419/darus-1234"""
    I = pdfcheck.ids([text])
    flat_ = {str(v).lower() for L in I.values() for v in L}
    ok(f"各学科的编号和仓库地址都认得出，断在行尾的网址接得起来 {sorted(flat_)}", all(any(w in v for v in flat_) for w in ("12345", "7abc", "gse123456", "10.5281/zenodo.12345", "prjna123456", "msv000081234", "phs000424", "s-biad144", "ds000117", "nct01234567", "chictr2000029308", "github:deep-mind/alphafold", "gitlab:gitlab.com/group/sub/proj", "hf:datasets/a/b", "pan.baidu.com/s/1abcdef_9", "10.6084/m9.figshare.1234567", "osf:ezcuj", "10.18419/darus-1234")) and not any("papers/" in v for v in flat_))
    S = [(2, "Code availability\nThe custom code used in this study is available at https://github.com/lab/tool."), (0, "Reads were aligned using STAR (https://github.com/alexdobin/STAR)."), (2, "Our code is at https://github.com/a/b"), (1, "Code: https://github.com/a/b"), (0, "We used Seurat (https://github.com/satijalab/seurat) for clustering."),
         (0, "Data availability\nData were analyzed using Seurat (https://github.com/satijalab/seurat)."), (0, "the implementation of Smith et al. (https://github.com/a/b)"), (2, "Code availability. All scripts have been deposited in https://github.com/a/b."), (1, "Datasets and models are publicly available at https://github.com/a/b"), (0, "The baseline is taken from https://github.com/a/b"),
         (0, "see https://github.com/a/b for details"), (2, "We release our code and models at https://github.com/a/b."), (2, "Data availability\nThe datasets generated during this study have been deposited in the Baidu Netdisk: https://github.com/a/b")]
    S += [(2, "Code availability\nAll code68 is available at http://www.github.com/a/b (https://doi.org/10.5281/zenodo.1)"), (2, "Availability of data and materials\nAll code is available at http://www.github.com/a/b. External software"), (0, "Code availability\nThe code repository is available at https://github.com/a/b.\nThe dataset was downloaded from\xa0https://github.com/a/b."),
          (2, "Software and Algorithms\nTool code repository (all experiments reported here were \nanalyzed with v1.0.0)\nThis paper\nhttps://github.com/a/b\n"), (0, "Data and code availability\nThe code repository is available at \nhttps://github.com/a/b.\nSoftware and algorithms\nProCapNet code repository\nCochran et \nal.64\nhttps://github.com/a/b\n")]
    bad = [(t, G.claim(t, re.search(r"github\.com/([\w-]+/[\w-]+)", t).group(1))) for w, t in S if G.claim(t, re.search(r"github\.com/([\w-]+/[\w-]+)", t).group(1)) != w]
    ok(f"论文提到一个代码仓库：是自己的，还是用了别人的 {bad}", not bad)
    S = [("johli", "Johannes Linder", 1), ("angelamyu", "Angela M. Yu", 1), ("angelamyu", "Angela Yu", 0), ("skoplik", "Sven Koplik", 1), ("jmschrei", "Jacob M. Schreiber", 1), ("wangli", "Li Wang", 1), ("johli", "Wei Li", 0), ("milin", "Michael Linton", 0), ("google", "Gang Li", 0), ("timoast", "Tim Stuart", 0), ("lzx325", "Zhongxiao Li", 0), ("tensorflow", "Ten Sor", 0), ("ihh", "Ian Holmes", 0)]
    bad = [x for x in S if G.handle(*x[:2]) != bool(x[2])]
    ok(f"账号是用作者的名字起的，算作者自己的 {bad}", not bad and G.vouch(None, paper(authors=["Johannes Linder"]), "github:johli/aparent") and G.vouch(None, paper(units=["Calico Life Sciences LLC"]), "github:calico/borzoi"))
    t = "\n".join(f"{i}\nsome text of this line" for i in range(1, 90)) + "\n90\nScripts are avail-91\nable at https://github.com/calico/multi-ism.92\n7\n93\nTable 5 has 12\n94"
    ok("预印本每行的行号去掉，网址和断词接得回来；不是行号的数字不动", pdfcheck.glue([t]).endswith("Scripts are available at https://github.com/calico/multi-ism.\n7\nTable 5 has 12") and "\n45\n" not in pdfcheck.glue([t]) and pdfcheck.unnumber("a\n1\nb\n2\nc\n3") == "a\n1\nb\n2\nc\n3")
    ok("数据集的登记对得上这篇论文才收", G.related(paper(authors=["Johannes Linder", "Bo Chen"]), ["johli"]) and not G.related(paper(authors=["Wei Zhou", "Bo Chen"]), ["johli"]) and G.related(paper(), ["Wang, Li", "Chen, Bo"]) and not G.related(paper(), ["Hill, Tom", "Lee, Ann"]) and G.related(paper(), ["Hill, Tom"], '{"isSupplementTo": "10.1000/TEST.1"}') and G.related(paper(), ["Hill, Tom"], title="Data from: " + paper()["title"]) and G.related(paper(), ["Team"], title="lab/tool: v1", good=("lab/tool",)))
    S = [(1, "Data can be downloaded from GEO (GSE30198)."), (1, "Deposited Data\nHEK-scRNA\nThis paper\nGEO: GSE30198\n"), (0, "Deposited Data\nHEK-scRNA\nThis paper\nGEO: GSE1\nHEK293 cells-Aseq\n51\nGEO: GSE30198\n"), (0, "Deposited data\nATAC-seq in THP-1\nNasser et al.2\nGEO: GSE30198\n"),
         (0, "Data availability. The RNA-seq data of Derti et al. is available on Gene Expression Omnibus (GSE30198) [92]."), (0, "Data availability\nThe data from Bogard and colleagues7 for the task are available at GEO GSE30198."), (0, "Data availability\nThe raw data were available at GEO under accession GSE30198. The aQTL data of Li et al. is available on GEO (GSE30198)."),
         (0, "3' UTR data were downloaded  \nfrom GEO (accession GSE30198)"), (0, "Data availability\nx\nReferences\n1. Chan M, Yuan H, Soifer I. Revisiting the Hayflick Limit. 2021. Accession GSE30198. Gene Expression Omnibus."), (0, "Accessed via accession. Dataset. Gene Expr Omnibus (GSE30198). 2012."),
         (0, "Fastq files were downloaded using sratoolkit (SRA ID's \nKowalski et al.\nPage 17\nCell. Author manuscript; available in PMC 2025 August 08.\nAuthor Manuscript\nAuthor Manuscript\nGSE30198 for A-seq)"), (0, "Data availability\nThe data from our previous publication33 can be found in GEO under accession code GSE30198."),
         (0, "The data sets used for the analyses described in this study were obtained from dbGaP under accession number GSE30198."), (1, "The MPRA data generated in this study is available on GEO (GSE30198) [78]. Public data were downloaded from GSE2."), (1, "Published data were downloaded from GEO (GSE2), and the new maps were deposited in GEO under GSE30198."),
         (1, "Data availability\nRaw reads: GEO GSE30198"), (0, "Data availability\nRaw reads: GEO GSE301987"), (0, "The model was trained on GSE30198 (Derti et al. 2012)")]
    bad = [t for w, t in S if D.mine(t, "GSE30198") != bool(w)]
    ok("只认明说的", D.mine("Source data have been deposited to Zenodo [https://doi.org/10.5281/zenodo.11398662].", "10.5281/zenodo.11398662", firm=True) and not D.mine("Data availability\nRaw reads: GEO GSE30198", "GSE30198", firm=True) and not D.mine("The model was downloaded from Zenodo (10.5281/zenodo.11398662)", "11398662", firm=True))
    seen, real = [], D.one_repo
    try:
        D.one_repo = lambda bx, n, r, how, strict: seen.append((r, strict))
        b = D.Box(None, paper(), tempfile.gettempdir(), 1, 0, None, "")
        D.gather(b, None, "Source data have been deposited to Zenodo (https://zenodo.org/records/7617270). Maps are at https://doi.org/10.5281/zenodo.1139866 for reuse.", {"仓库": ["zenodo:7617270", "10.5281/zenodo.1139866"]}, "正文")
        D.gather(b, None, "Source data have been deposited to Zenodo (https://zenodo.org/records/7617271).", {"仓库": ["zenodo:7617271"]}, "「README」", deep=True)
        got, seen = seen, []
        net = type("N", (), {"text": lambda s, u, **k: ("Code for " + paper()["title"] if "/tool-ok/" in u else "A tool", "")})()
        t = "Code: https://github.com/lab/tool. Code: https://github.com/lab/tool-ok. Code: https://github.com/wangli/kit."
        F = {"仓库": ["github:lab/tool", "github:lab/tool-ok", "github:wangli/kit"]}
        for deep in (True, False):
            b = D.Box(None, paper(authors=["Li Wang", "Bo Chen"]), tempfile.gettempdir(), 1, 0, None, "")
            b.good.add("lab/code")
            D.gather(b, net, t, F, "这里", deep)
        tools, seen = [r for r, _ in seen], got
    finally:
        D.one_repo = real
    ok(f"同一个课题组别的工具，从附件里翻出来的不收，除非它的说明里写着这篇论文；正文里写的才看主人是谁 {tools}", tools == ["github:lab/tool-ok", "github:lab/tool", "github:lab/tool-ok", "github:wangli/kit"])
    ok("名字的前半截和别的仓库一样，不能借用那一个的说法", G.claim("Code availability\nWe used Borzoi (https://github.com/a/borzoi).\nOur scripts are available at https://github.com/a/borzoi-paper.", "a/borzoi") == 0
       and G.claim("Code availability\nOur scripts are available at https://github.com/a/borzoi107.", "a/borzoi") == 2 and G.claim("Code availability\nOur scripts are available at https://github.com/a/borzoi.git", "a/borzoi") == 2)
    S = [(1, "Methods\nThe trial was registered at ClinicalTrials.gov (NCT01234567)."), (1, "(Funded by X; ClinicalTrials.gov number, NCT01234567.)\nReferences\n1. Smith J. A trial. N Engl J Med 2019;1:2."), (0, "in the registered trial of Smith et al. (NCT01234567)"),
         (0, "\n19.\n2seventy bio. A phase 1/2 study of bbT369. https://clinicaltrials.gov/ct2/show/NCT01234567 (2022).\n"), (0, "\n12. Smith J, Hill T. A phase 2 study. ClinicalTrials.gov identifier: NCT01234567. Lancet 1, 2.\n")]
    ok("参考文献里的、别人的临床试验登记号，不当成自己的", all(G.trial(t, "NCT01234567") == bool(w) for w, t in S))
    I = lambda t: pdfcheck.ids([t]).get("CCDC", [])
    ok("基因名 CCDC134 后面跟着基因编号，不是晶体编号", not I("CCDC134\tENSG00000100147\tchr22:42222303") and not I("CCDC22 chrX:49106609-49106897 NM_014009") and I("CCDC 2012345") == I("CCDC-2012345") == I("CCDC2012345") == I("CCDC deposition number 2012345") == ["2012345"])
    ok(f"正文明说是自己存进去的数据集，不用再核对作者；没明说的、从附件里翻出来的都要核对 {seen}", sorted(seen) == [("10.5281/zenodo.1139866", True), ("zenodo:7617270", False), ("zenodo:7617271", True)])
    ok(f"编号是自己的还是别人的：离得最近的说法算数；资源表看来源那一栏，参考文献里的不算，页眉切不断句子 {bad}", not bad)
    ok("仓库名字后面粘着的文献序号、行号去掉", pdfcheck.ids(["Code: https://github.com/calico/baskerville.652 and https://github.com/a/v2.0 and https://github.com/b/socket.io"])["仓库"] == ["github:a/v2.0", "github:b/socket.io", "github:calico/baskerville"])
    ok("同一句话里写着「下载自」的，是别人的数据", D.mine("Data availability. Reads were deposited in GEO under GSE111111. Public data were downloaded from GEO (GSE222222).", "GSE111111") and not D.mine("Data availability. Reads were deposited in GEO under GSE111111. Public data were downloaded from GEO (GSE222222).", "GSE222222"))

    d = tempfile.mkdtemp()
    try:
        def put(n, b):
            with open(os.path.join(d, n), "wb") as f:
                f.write(b)
            return os.path.join(d, n)

        def packed(n, **F):
            b = io.BytesIO()
            with zipfile.ZipFile(b, "w") as z:
                for k, v in F.items():
                    z.writestr(k.replace("__", "/").replace("_dot_", "."), v)
            return put(n, b.getvalue())
        ok("假文件认得出：网页、报错、空文件、LFS 占位、坏压缩包", C.fake(put("a.pdf", b"<!DOCTYPE html><html>login</html>")) and C.fake(put("b.csv", b"")) and C.fake(put("c.xlsx", b"PK\x03\x04broken")) and C.fake(put("d.csv", b"version https://git-lfs.github.com/spec/v1\noid sha256:1\nsize 99\n")) and C.fake(put("e.zip", b'{"error": "not found"}'))
           and not C.fake(put("f.csv", b"a,b\n1,2\n")) and not C.fake(put("g.pdf", b"%PDF-1.4\n...")) and not C.fake(packed("h.zip", a="1")))
        ok("Excel 写出工作表名，压缩包写出里面有什么，表格写出各列", "Fig 1b" in C.inside(packed("i.xlsx", xl__workbook_dot_xml='<workbook><sheets><sheet name="Fig 1b"/><sheet name="Sheet2"/></sheets></workbook>'))[0] and "里面有 2 个文件" in C.inside(packed("j.zip", a="1", b="2"))[0] and C.inside(put("k.csv", b"gene,count\nA,1\n"))[0] == "表格，各列是：gene、count" and not C.columns("This is a note, with a comma\nand another, too"))
        packed("l.zip", repo__data_dot_bin="version https://git-lfs.github.com/spec/v1\noid sha256:" + "0" * 64 + "\nsize 12345\n")
        ok("代码压缩包里的 LFS 占位文件认得出，知道真正有多大", C.lfs(os.path.join(d, "l.zip")) == [("data.bin", 12345)])
    finally:
        shutil.rmtree(d, ignore_errors=True)

    t = "\n".join(R.matched(paper(n=1, data=[dict(kind="补充材料", name="mmc2.xlsx", path="补充材料" + os.sep + "mmc2.xlsx", size=5, state="已下载", url="u", src="出版社（Elsevier）", guess=True)], tally=[["Table", "1", "补充材料" + os.sep + "mmc2.xlsx"]])))
    ok("文件上没写是哪一个、按先后顺序推断出来的，要注明\n" + t, "Supplementary Table 1（附表），文件上没写是哪一个，是按先后顺序推断的" in t)
    f = lambda n, **k: dict(dict(kind="原始数据", name=n, path=os.path.join("原始数据", n), size=5, state="已下载", url="https://a.org/" + n, src="PMC 云端"), **k)
    p = paper(n=1, data=[f("a_MOESM4_ESM.xlsx", label="Source Data Fig. 1", part="正文图 1", has="工作表：Fig 1b", sha="ab" * 32), f("z.csv", item="DOI 10.5281/zenodo.1", src="Zenodo", how="登记里写着这篇论文的 DOI", title="Data for the test", ver="v2"), f("s1.xlsx", item="DOI 10.5281/zenodo.1", src="Zenodo", state="和「a_MOESM4_ESM.xlsx」是同一个文件，" + G.ONCE),
                         f("big.h5", size=9e9, state="超过 100MB，没下载", item="DOI 10.5281/zenodo.2", src="Zenodo")], tally=[["Table", 1, os.path.join("原始数据", "a_MOESM4_ESM.xlsx")], ["Data", 2, ""]], avail=["Data are at Zenodo."], theirs=["GEO GSE222222"], stale=[os.path.join("原始数据", "GSE9")])
    t = "\n".join(R.matched(p))
    ok("info.txt：哪个文件对应论文的哪一部分、里面有什么、从哪来、凭什么说是这篇的\n" + t, all(x in t for x in ("原始数据/a_MOESM4_ESM.xlsx", "对应论文里的：Supplementary Table 1（附表）；正文图 1", "里面有：工作表：Fig 1b", "- DOI 10.5281/zenodo.1：Data for the test　版本：v2", "网页：https://doi.org/10.5281/zenodo.1", "怎么知道是这篇论文的：登记里写着这篇论文的 DOI", "是同一个文件")) and "big.h5" not in t)
    d = tempfile.mkdtemp()
    try:
        R.info(dict(p, status="确认", why="x", role=["第一作者"], maybe=False, ncorr=1, tier=1, file="x", ver="正式版", tally=p["tally"] + [["Fig.", "1–3", C.HERE]]), d)
        with open(os.path.join(d, "info.txt"), encoding="utf-8-sig") as h:
            t = h.read()
    finally:
        shutil.rmtree(d, ignore_errors=True)
    ok("info.txt 里六样都有：对应关系、附件对账、没下载的、声明原文、别人的数据、以前收错的\n" + t, all(x in t for x in ("以前收过、这一次没有认定是这篇论文的（文件还留着，用不上可以自己删掉）：\n- 原始数据/GSE9", "附件、数据、代码和论文的对应关系：\n- 原始数据/a_MOESM4_ESM.xlsx", "拿到了没有：\n- Supplementary Table 1：原始数据/a_MOESM4_ESM.xlsx", "- Supplementary Fig. 1–3：没有单独的文件，就印在正文 PDF 的后面", "- DOI 10.5281/zenodo.2：big.h5（", "声明（原文）：\n- Data are at Zenodo.", "（没有下载）：\n- GEO GSE222222")))
    ok("论文提到、哪里都没有的附件要说；整条没下下来的数据给链接", R.missing(p)[1] == "- Supplementary Data 2：没有找到" and R.outside(p) == [("10.5281/zenodo.2", "https://doi.org/10.5281/zenodo.2")])


def counts():
    """学术成果统计：数字数得对；查不到的那一行不写。"""
    import stats as T
    ok("H 指数", [T.hindex(x) for x in ([], [0, 0], [1], [10, 8, 5, 4, 3], [25, 8, 5, 3, 3])] == [0, 0, 1, 4, 3])
    c = lambda j, i=("1-1",), **k: T.cns(dict(journal=j, issn=list(i), is_pre=False, **k))
    ok("CNS 正刊和子刊", [c("Nature", ["0028-0836"]), c("Science", []), c("Cell", ["0092-8674"]), c("Nature Communications"), c("Nature Reviews Cancer"), c("Science Advances"), c("Trends in Cell Biology"), c("Molecular Cell")] == [1, 1, 1, 2, 2, 2, 2, 2]
       and not any((c("Scientific Reports"), c("npj Quantum Materials"), c("Communications Biology"), c("Nature and Science of Sleep"), c("Cell Research"), c("Science China Life Sciences"), c("Structure", []), T.cns(dict(journal="Nature", issn=[], is_pre=True)))))
    now = lambda s: T.honor(dict(jobs=[s + "（One University，2019 年至今）"]))
    ok("现任教授才称教授", now("Professor") == now("教授") == "教授" and not any(now(x) for x in ("Assistant Professor", "Associate Professor", "Visiting Professor", "副教授", "助理教授", "Postdoc")) and not T.honor(dict(jobs=["Professor（One University，2001–2009）"])) and not T.honor({}))
    w = lambda i, role, me=0, **k: dict(dict(paper(n=i, status="确认", role=role, role2=True, me=me, nauth=3, ncorr=1, corrs=1, maybe=False, cited=i, zone=[i % 2, "x"], issn=["1-1"], news=dict(when="2026-12-29", out=i == 1, items=[dict(kind="更正")] * (i == 2), miss=[])), **k))
    P = [w(1, ["第一作者", "通讯作者"]), w(2, ["共同第一作者"]), w(3, ["通讯作者"], ncorr=2, corrs=2), w(4, [], 1, journal="Nature", issn=["0028-0836"]), w(5, [], 2, last=True), w(6, ["第一作者"], status="待核")]
    S = dict(papers=P, who=dict(kind="person"))
    r, tips = T.rows(S)
    ok(f"各项数量 {r}", r == [("检索到的论文", "5篇"), ("第一作者论文", "1篇"), ("共同第一作者论文", "1篇"), ("通讯作者论文", "2篇"), ("独立通讯作者论文", "1篇"), ("普通合作署名论文", "1篇"), ("CNS正刊论文", "1篇"), ("CNS子刊论文", "0篇"), ("中科院一区论文", "3篇"), ("总被引次数", "15次"), ("H指数", "3"), ("撤稿论文", "1篇"), ("发表勘误的论文", "1篇")])
    ok(f"数不准的地方在表下面说清楚 {tips}", any("另有 1 篇拿不准" in x for x in tips) and any("1 篇排在最后一位" in x for x in tips) and any("都逐篇看过正文" in x for x in tips) and any("未查到记录 ≠ 保证未被撤回" in x for x in tips))
    for p in P:
        p.update(zone=[0, ""], news=None, cited=None, role2=False)
    k = [a for a, _ in T.rows(S)[0]]
    ok(f"查不到的行不写，不拿 0 充数 {k}", not {"中科院一区论文", "总被引次数", "H指数", "撤稿论文", "发表勘误的论文", "共同第一作者论文"} & set(k) and "检索到的论文" in k)
    ok("机构不写作者类型", not any("作者" in a or "署名" in a for a, _ in T.rows(dict(S, who=dict(kind="org")))[0]) and T.rows(dict(papers=[], who={})) == ([], []))


def thrifty():
    """省着用、防封：查过的不再问；网站说请求太多就放慢，再不行歇一阵，歇完只试一次；几条命令之间互相知道；本机的账本坏了、打不开都不耽误干活。"""
    import run, json, shutil, time, types, common, fetch, show, store
    base, home, real, clock = tempfile.mkdtemp(), common.HOME, (time.time, time.sleep), [time.time()]
    t0, opened = clock[0], []

    def resp(st, url, body=b"{}", **h):
        return types.SimpleNamespace(status_code=st, url=url, headers={k.replace("_", "-"): v for k, v in h.items()}, history=[], ok=st < 400, encoding="utf-8", text=body.decode(), close=lambda: None, iter_content=lambda n: iter([body]), json=lambda: json.loads(body))

    def fresh():
        n = common.Net()
        opened.append(n.store)
        return n

    def web(net, f):                                    # 假装联网，记下什么时候问了哪个网址
        log = []
        net.s = types.SimpleNamespace(request=lambda m, u, **k: log.append((clock[0] - t0, u)) or f(u, len(log)))
        return log
    try:
        common.HOME, time.time, time.sleep = base, lambda: clock[0], lambda s: clock.__setitem__(0, clock[0] + s)
        net = fresh()
        log = web(net, lambda u, n: resp(200, u, b'{"a": 1}'))
        two = [net.json("https://a.org/x", {"q": 1}) for _ in range(2)]
        n2 = fresh()
        l2 = web(n2, lambda u, n: resp(500, u))
        ok("查过的不再问，另一条命令也不再问", two == [{"a": 1}] * 2 and len(log) == 1 and n2.json("https://a.org/x", {"q": 1}) == {"a": 1} and not l2)
        clock[0] += 8 * 86400
        ok("过期了才再问", net.json("https://a.org/x", {"q": 1}) == {"a": 1} and len(log) == 2)
        seen, mail = [], os.environ.pop("CROSSREF_EMAIL", None)
        net.s = types.SimpleNamespace(request=lambda m, u, params=None, **k: seen.append((params, k.get("headers"))) or resp(200, u))
        net.json("https://api.crossref.org/works", {"q": 2}), net.json("https://api.openalex.org/works", {"q": 2})
        if mail:
            os.environ["CROSSREF_EMAIL"] = mail
        ok(f"用户没填邮箱的，查论文库不带任何邮箱 {seen}", len(seen) == 2 and "@" not in str(seen) + common.UA and "mailto" not in str(seen))
        log = web(net, lambda u, n: resp(404, u))
        net.json("https://a.org/y"), net.json("https://a.org/y")
        n = len(log)
        clock[0] += 4 * 86400
        net.json("https://a.org/y")
        ok("「没有这一条」只记 3 天", (n, len(log)) == (1, 2))
        log = web(net, lambda u, n: resp(200, u, b"<html>hello"))
        ok("不常变的网页也记；没说要记的每次都取", net.text("https://b.org/", days=3)[0] == net.text("https://b.org/", days=3)[0] == "<html>hello" and len(log) == 1 and net.text("https://b.org/")[0] and len(log) == 2)

        log = web(net, lambda u, n: resp(429, u))
        net.request("https://c.org/1")
        gap = [round(b[0] - a[0]) for a, b in zip(log, log[1:])]
        ok(f"说请求太多：越隔越久，连着 4 次就歇 5 分钟 {gap}", len(log) == 4 and gap == sorted(gap) and gap[-1] > gap[0] and 290 < net.rest["c.org"][0] - clock[0] <= 300)
        n3 = fresh()
        l3 = web(n3, lambda u, n: resp(200, u))
        ok("歇着的时候一次都不问，别的命令也不问", net.request("https://c.org/2") is None and net.text("https://c.org/a/2")[1].startswith("暂时停用到") and len(log) == 4 and n3.request("https://c.org/b/3") is None and not l3)
        ok("告诉用户哪个网站停着；这些论文算暂时没下到，还会再试", "c.org 暂时停用到" in net.notes() and fetch.TEMP.search(net.dead("https://c.org/1")))
        ok("小窗只放得下两行：停着三个以上的，写一个，别的报个数", show.paused(dict(rest="a.org 暂停；b.org 暂停；c.org 暂停")) == "a.org 暂停；另外还有 2 个网站也歇着，别的途径照常下载。" and show.paused(dict(rest="a.org 暂停；b.org 暂停")) == "a.org 暂停；b.org 暂停，别的途径照常下载。")
        ok("小窗里也写出来，没有停着的就什么都不写", show.paused(dict(rest=net.notes(False), wall=2)) == net.notes(False) + "，别的途径照常下载。　有 2 个网站要过人机验证，没有硬闯，最后会列出链接。" and show.paused({}) == show.paused(dict(rest="", wall=0)) == "")
        clock[0] = net.rest["c.org"][0] + 1
        net.request("https://c.org/4")
        ok("歇完只试一次，还不行就歇更久", len(log) == 5 and 590 < net.rest["c.org"][0] - clock[0] <= 600)
        clock[0] += 601
        web(net, lambda u, n: resp(200, u))
        ok("好了就恢复", net.request("https://c.org/5").ok and not net.notes() and not net.store.rests())
        log = web(net, lambda u, n: resp(429, u, Retry_After="1800"))
        net.request("https://d.org/1")
        ok("网站说了过多久再来，就照它说的", len(log) == 1 and 1790 < net.rest["d.org"][0] - clock[0] <= 1800)
        net.rest["e.org"] = clock[0] + 400, 1
        L = [dict(tried=[["途径", h, "暂时停用"] for h in ("d.org", "e.org", "f.org")])]
        ok(f"重试前要等网站歇完：10 分钟以内的等，更久的不干等 {run.rested(net, L, 45)}", run.rested(net, L, 45) == (403, ["e.org"]) and run.rested(net, [], 45) == (45, []))
        net.rest.pop("e.org")
        log = web(net, lambda u, n: resp(503, u, b"<html>Downloads are temporarily unavailable", Retry_After="86400") if "/content/" in u else resp(200, u, b"<html>an article"))
        w = net.text("https://s.org/content/pdf/1.pdf")[1], net.text("https://s.org/content/pdf/2.pdf")[1], net.text("https://s.org/article/1")[0]
        ok(f"网站只停了 PDF 下载：只歇这一类地址，文章网页照样能开 {w}", len(log) == 2 and w[0] == w[1] and "这会儿不能下载" in w[0] and w[2] == "<html>an article" and "s.org/content 暂时停用到" in net.notes() and "s.org/content" in fresh().rest)
        clock[0] = net.rest["s.org/content"][0] + 1
        web(net, lambda u, n: resp(200, u, b"<html>ok"))
        ok("它好了就恢复", net.text("https://s.org/content/pdf/3.pdf")[0] and "s.org" not in net.notes() and "s.org/content" not in fresh().rest)
        log = web(net, lambda u, n: resp(503, u, b"<html>oops") if "/pdf/" in u else resp(200, u, b"<html>an article"))
        w = [net.text(f"https://u.org/pdf/{i}", tries=1)[1] for i in range(5)]
        ok(f"连着 3 次 503 的，也只停这一类地址 {w[-1]}", sum("/pdf/" in str(x) for x in log) == 3 and w[-1] == "网站拒绝脚本访问" and net.text("https://u.org/article/1")[0] and not net.dead("https://u.org/article/2"))

        log = web(net, lambda u, n: resp(429, u, b"<html>Just a moment...", cf_mitigated="challenge"))
        w = [net.text(f"https://i.org/article/{i}/pdf")[1] for i in range(3)]
        ok(f"把人机验证写成「请求太多」的：碰一下就认出来，不等也不再撞 {w[0]}", len(log) == 1 and w == ["要人机验证"] * 3 and "i.org" not in net.rest and "i.org" not in net.notes(False))

        def wall(u, n):                                 # doi.org 转到同一家出版社，那家要人机验证
            r = resp(403, f"https://pub{u[-1]}.pub.org/a", b"captcha: verify you are human")
            r.history = [resp(302, u)]
            return r
        log = web(net, lambda u, n: wall(u, n))
        w = [net.text(f"https://doi.org/10.9999/{i}")[1] for i in (1, 1, 1, 1)]
        ok(f"同一家出版社两次要人机验证，它的别的论文不再去撞 {w[0]}", len(log) == 2 and w == ["要人机验证"] * 4)
        n4 = common.Net(cache=False)
        n4.took["x.org"] = 120
        ok("从同一家出版社下得越多，隔得越久", [n4._gate(h)[1] for h in ("y.org", "x.org")] == [1, 3])
        web(net, lambda u, n: resp(200, u, b'{"results": []}', X_RateLimit_Remaining="120", X_RateLimit_Reset="3600"))
        net.json("https://api.openalex.org/works", {"filter": "a"})
        ok("论文库的免费额度快用完了要提醒，下一条命令一开始就知道，到点了就不提", "只剩 120 次" in net.thrift() and "只剩 120 次" in fresh().thrift() and clock.__setitem__(0, clock[0] + 3700) is None and not fresh().thrift())

        time.time, time.sleep = real
        f = os.path.join(base, "坏.sqlite3")
        with open(f, "wb") as h:
            h.write(b"not a database" * 100)
        s = store.Store(f)
        opened.append(s)
        ok("账本坏了：另开一本", s.put("a", 1) and s.get("a", 1)[1] == 1)
        os.makedirs(os.path.join(base, "夹"))
        s = store.Store(os.path.join(base, "夹"))
        ok("账本打不开：当没有，照常干活", s.get("a", 1) is None and not s.put("a", 1) and s.rests() == {} and s.tick("x") == 1 and s.note("a") == (0, None))
        n5 = fresh()
        n5.store.close()
        log = web(n5, lambda u, n: resp(200, u, b'{"a": 2}'))
        n6 = n5.json("https://f.org/"), n5.json("https://f.org/")
        n7 = fresh()
        l7 = web(n7, lambda u, n: resp(500, u))
        ok("打不开时一条存一个文件；以前这样存下的，账本好了接着用", n6 == ({"a": 2},) * 2 and len(log) == 1 and n7.json("https://f.org/") == {"a": 2} and not l7)
    finally:
        common.HOME, (time.time, time.sleep) = home, real
        for s in opened:
            s.close()
        shutil.rmtree(base, ignore_errors=True)


def zonejs():
    """网页版的分区查询（cas.js）：用编造的表，和 Python 查的结果比一比。电脑上没有 Node 的不查。"""
    import json, shutil, subprocess
    node = shutil.which("node")
    if not node:
        return
    code = """const c = require(process.argv[1]);
const table = "Journal,ISSN/EISSN,大类,大类分区,Top\\nPhysical Review Letters,0031-9007/1079-7114,物理与天体物理,1 [3/90],是\\nNature Structural & Molecular Biology,1545-9993,生物学,1 [9/99],是\\nJournal of Tests,1000-0001,化学,3 [1/2],否\\nTest Notes,1000-0002,化学,4 [1/2],否\\n";
c.casZones(["physical review letters", "1079-7114", "Phys. Rev. Lett.", "Nature Structural Biology", "Journal of Tests", "Test Notes", "Unknown Letters"], { table, fetch: () => { throw new Error("不该联网"); } })
  .then((r) => console.log(JSON.stringify(r.map((x) => [x.found, x.zone, x.top || false, x.folder || "", x.text])))).catch((e) => { console.log("出错 " + e.message); });"""
    try:
        r = subprocess.run([node, "-e", code, os.path.join(os.path.dirname(os.path.abspath(__file__)), "cas.js")], capture_output=True, timeout=60, stdin=subprocess.DEVNULL)
        L = json.loads(r.stdout.decode("utf-8"))
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        if isinstance(e, ValueError):                   # 太旧的 Node 不认识新的写法：不算程序的错
            v = subprocess.run([node, "-v"], capture_output=True, text=True, timeout=30).stdout
            ok(f"cas.js 能运行（Node {v.strip()}）", not v.startswith("v") or int(v[1:].split(".")[0]) < 18)
        return
    ok(f"网页版：刊名、刊号、缩写、旧刊名都查得到，查不到的照实说 {L}", [x[:4] for x in L[:6]] == [[True, 1, True, "Top5%（1区）"]] * 4 + [[True, 3, False, "Top20%~50%（3区）"], [True, 4, False, "others"]] and L[6][:2] == [False, 0] and "1 区（物理与天体物理" in L[0][4])


def sheets():
    """读清单：文献软件导出的文件、Word、Excel、PDF、从 PDF 复制来的文字，都拆得成一条条；正文、标题、致谢不当文献；读不了的说清楚怎么办。"""
    import json, shutil, zipfile, pymupdf, sheet as H
    d = tempfile.mkdtemp()
    A, D, B = "Highly accurate protein structure prediction with AlphaFold", "10.1038/s41586-021-03819-2", "Deep residual learning for image recognition"
    W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    X = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    para = lambda s: f"<w:p><w:r><w:t>{s}</w:t></w:r></w:p>"
    link = lambda i, u: f'<Relationships><Relationship Id="{i}" Target="{u}"/></Relationships>'
    key = lambda x: (x.get("title") or x.get("raw") or "", x.get("doi") or "", (x.get("authors") or [""])[0], x.get("year") or 0)

    def put(name, s, enc="utf-8"):
        f = os.path.join(d, name)
        if isinstance(s, dict):
            with zipfile.ZipFile(f, "w") as z:
                for k, v in s.items():
                    z.writestr(k, v)
        else:
            with open(f, "wb") as h:
                h.write(s if isinstance(s, bytes) else s.encode(enc))
        return f

    def sheet_(rows, links=""):                         # 一张 Excel 表：字都放在公用的字表里
        S, out = [], ""
        for i, r in enumerate(rows, 1):
            out += f'<row r="{i}">'
            for k, c in enumerate(r):
                if c != "":
                    S.append(str(c))
                    out += f'<c r="{chr(65 + k)}{i}" t="s"><v>{len(S) - 1}</v></c>'
            out += "</row>"
        return {"xl/sharedStrings.xml": f"<sst {X}>" + "".join(f"<si><t>{s}</t></si>" for s in S) + "</sst>", "xl/worksheets/sheet1.xml": f"<worksheet {X}><sheetData>{out}</sheetData>{links}</worksheet>"}
    ZH = "钙钛矿太阳能电池稳定性研究进展"
    first = (A, D, "Jumper, John", 2021)
    try:
        # 一、文献软件导出的，题目、作者本来就是分开的
        for name, s, want in (
                ("a.ris", f"TY  - JOUR\nAU  - Jumper, John\nAU  - Evans, R\nTI  - {A}\nJO  - Nature\nVL  - 596\nSP  - 583\nPY  - 2021\nDO  - {D}\nER  - \n\nTY  - BOOK\nAU  - Foo, B\nTI  - A book of things\nPY  - 2017\nER  - \n", [first, ("A book of things", "", "Foo, B", 2017)]),
                ("a.nbib", f"PMID- 34265844\nDP  - 2021 Aug\nTI  - Highly accurate protein structure prediction with\n      AlphaFold\nLID - {D} [doi]\nFAU - Jumper, John\nAU  - Jumper J\n\nPMID- 24848744\nDP  - 2014\nTI  - Something else\nAU  - Foo B\n", [first, ("Something else", "", "Foo B", 2014)]),
                ("a.bib", "@article{j, title={Highly accurate {protein} structure prediction with {AlphaFold}}, author={Jumper, John and Evans, R}, year={2021}, doi={" + D + "}}\n@misc{v, title = \"Attention is all you need\", author={Vaswani, A}, eprint={1706.03762}, archivePrefix={arXiv}, year=2017}\n@comment{x, title={no}}\n", [first, ("Attention is all you need", "", "Vaswani, A", 2017)]),
                ("知网.net", f"%0 Journal Article\n%A 张三\n%A 李四\n%T {ZH}\n%J 物理学报\n%D 2021\n", [(ZH, "", "张三", 2021)]),
                ("wos.txt", f"FN Clarivate\nVR 1.0\nPT J\nAU Jumper, John\n   Evans, R\nTI Highly accurate protein structure prediction with\n   AlphaFold\nSO NATURE\nPY 2021\nDI {D}\nER\n\nEF\n", [first]),
                ("a.xml", f"<xml><records><record><ref-type name=\"Journal Article\">17</ref-type><contributors><authors><author><style>Jumper, John</style></author></authors></contributors><titles><title><style>{A}</style></title></titles><dates><year><style>2021</style></year></dates><electronic-resource-num>{D}</electronic-resource-num></record></records></xml>", [first]),
                ("a.json", json.dumps([dict(title=A, DOI=D, author=[dict(literal="Jumper, John")], issued={"date-parts": [[2021, 8]]})]), [first]),
                ("表.csv", f"序号,论文题目,作者,期刊,年份,DOI号\n1,{A},\"Jumper, John; Evans, R\",Nature,2021,https://doi.org/{D}\n2,{ZH},张三；李四,物理学报,2021,\n".encode("gb18030"), [first, (ZH, "", "张三", 2021)]),
                ("表.xlsx", sheet_([["我的论文清单"], ["序号", "", "Title", "Year", "DOI", "Authors"], [1, "", A, 2021, D, "Jumper, John"], [2, "", B, "", "10.1109/CVPR.2016.90"]]), [first, (B, "10.1109/cvpr.2016.90", "", 0)]),
                ("另有说明页.xlsx", dict(sheet_([["DOI", "Title", "Authors", "Year"], [D, A, "Jumper, John", 2021]]), **{f"xl/worksheets/sheet{i}.xml": f'<worksheet {X}><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>{t}</t></is></c></row></sheetData></worksheet>' for i, t in ((2, "这一页是给自己看的：周五之前下完，打印出来带去组会。"), (3, "10.1038/nature13306"))}), [first, ("10.1038/nature13306", "", "", 0)]),
                ("只有一列.xlsx", sheet_([[B], [ZH], [D]]), [(B, "", "", 0), (ZH, "", "", 0), (D, "", "", 0)]),
                ("藏在链接里.xlsx", dict(sheet_([["题目", "链接"], [B, "点这里"]], '<hyperlinks><hyperlink ref="B2" r:id="r1"/></hyperlinks>'), **{"xl/worksheets/_rels/sheet1.xml.rels": link("r1", "https://doi.org/10.1109/CVPR.2016.90")}), [(B, "10.1109/cvpr.2016.90", "", 0)])):
            R = H.file(put(name, s))[0]
            ok(f"读清单：{name} {[key(x) for x in R]}", [key(x) for x in R] == want)
        ok("读清单：期刊、卷、页、arXiv 编号、书，都带上", [H.file(os.path.join(d, "a.ris"))[0][0][k] for k in ("journal", "volume", "page")] == ["Nature", "596", "583"] and H.file(os.path.join(d, "a.bib"))[0][1]["arxiv"] == "1706.03762" and H.file(os.path.join(d, "a.ris"))[0][1]["kind"] == "book")

        # 二、一大段文字：带编号的、断了行的、没有编号的、全在一段里的
        raw = lambda f: [x["raw"] for x in H.file(f)[0]]
        J1, J2 = f"Jumper J, Evans R, et al. {A}[J]. Nature, 2021, 596: 583-589.", "He K, Zhang X, et al. Deep residual learning for image recognition[C]//CVPR. 2016: 770-778. doi: 10.1109/CVPR.2016.90."
        f = put("编号.txt", f"参考文献\n[1] 张三, 李四. {ZH}[J]. 物理学报, 2021, 70(1): 12-30.\n[2] Jumper J, Evans R, et al. Highly accurate protein structure\nprediction with AlphaFold[J]. Nature, 2021, 596: 583-589.\n[3] 王五. 半导体物理[M]. 北京: 科学出版社, 2005.\n[4] {J2.replace('1109/', '1109/' + chr(10))}\n致谢\n感谢大家一直以来的帮助，2021 年 6 月\n")
        ok(f"带编号、断了行的：接得起来，标题和致谢不算 {raw(f)}", raw(f) == [f"张三, 李四. {ZH}[J]. 物理学报, 2021, 70(1): 12-30.", J1, "王五. 半导体物理[M]. 北京: 科学出版社, 2005.", J2] and [x["no"] for x in H.file(f)[0]] == [1, 2, 3, 4])
        f = put("没编号.txt", "References\n\nWang, S., & Tamis, C. S. (2003). Do child-rearing values in Taiwan and\nthe United States reflect cultural values? Journal of\nPsychology, 34(6), 629-642.\nZhao, D., & Qiu, Y. (2020). A second paper about something. Nature, 5(2),\n11-20. https://doi.org/10.1038/\ns41586-021-03819-2\nSmith, J. A. (1999). The third paper. Science, 100, 1-2.\n")
        ok(f"没有编号、断了行的：按作者和年份分开，断开的 DOI 接上 {raw(f)}", [x[:8] for x in raw(f)] == ["Wang, S.", "Zhao, D.", "Smith, J"] and raw(f)[1].endswith("https://doi.org/" + D))
        ok("全在一段里的", raw(put("一段.txt", "1. Foo A. First title here. Nature 2020;1:1-2. 2. Baz C. Second title here. Science 2021;2:3-4. 3. Qux D. Third one goes here. Cell 2022;3:5-6.")) == ["Foo A. First title here. Nature 2020;1:1-2.", "Baz C. Second title here. Science 2021;2:3-4.", "Qux D. Third one goes here. Cell 2022;3:5-6."])
        L = ["2019. Foo A. First title is long enough. Nature 1, 2.", "2020. Baz C. Second title is long enough. Science 2, 3.", "2021. Qux D. Third title is long enough. Cell 3, 4."]
        ok(f"行首的年份不是编号 {raw(put('年份.txt', chr(10).join(L)))}", raw(os.path.join(d, "年份.txt")) == L)
        L = ["Attention is all you need", B, ZH, D, "https://www.nature.com/articles/nature13306", "PMID: 24848744"]
        ok("一行一条：题目、DOI、网址混着写", raw(put("题目.txt", "\n".join(L[:2] + [""] + L[2:]) + "\n")) == L)

        # 三、Word：正文不算；链接后面藏着的 DOI 带上；文献全在脚注里的，只要脚注
        body = "这是论文的正文，写于2020年，引用了 Smith 等人的工作，这一段不应该算文献，它也有三十个字以上。"
        f = put("论文.docx", {"word/document.xml": f"<w:document {W}><w:body>" + para(body) + para("参考文献") + para(J1) + '<w:p><w:r><w:t>Foo B. Another title about things. Cell. 2020;1:2.</w:t></w:r><w:hyperlink r:id="r1"><w:r><w:t> Link</w:t></w:r></w:hyperlink></w:p>' + "</w:body></w:document>", "word/_rels/document.xml.rels": link("r1", "https://doi.org/" + D)})
        ok(f"Word：从「参考文献」往后取，链接里的 DOI 带上 {raw(f)}", raw(f) == [J1, f"Foo B. Another title about things. Cell. 2020;1:2. Link doi:{D}"])
        f = put("脚注.docx", {"word/document.xml": f"<w:document {W}><w:body>{para(body)}</w:body></w:document>", "word/footnotes.xml": f"<w:footnotes {W}>" + "".join(f'<w:footnote w:id="{i}">{para(s)}</w:footnote>' for i, s in enumerate(("张三：《" + ZH + "》，《物理学报》2021年第1期，第12页。", "同上，第13页。", J1))) + "</w:footnotes>"})
        ok(f"Word：文献都在脚注里的，不收正文 {raw(f)}", [x[:3] for x in raw(f)] == ["张三：", "Jum"])

        # 四、PDF：末尾的参考文献，按编号或者悬挂缩进来拆
        def book(name, refs, step=0):
            q = pymupdf.open()
            q.new_page().insert_textbox(pymupdf.Rect(50, 50, 550, 700), "A paper about things in 2020\n" + FILL, fontsize=10)
            g, y = q.new_page(), 60
            for s in ["References"] + refs + ["Figure legends", "Figure 1. Smith measured many things in 2019 and wrote them down here."]:
                g.insert_text((50 + step * s.startswith("  "), y), s.strip(), fontsize=9)
                y += 12
            q.save(os.path.join(d, name))
            q.close()
            return os.path.join(d, name)
        want = ["Jumper J, Evans R. Highly accurate protein struc" + H.SOFT + "ture prediction with AlphaFold. Nature 596, 583 (2021).", "He K, Zhang X. Deep residual learning. CVPR 770 (2016).", "Foo B. A third title that is long enough. Cell 1, 2 (2019).", "Baz C. A fourth title that is long enough. Cell 3, 4 (2018)."]
        text_ = ["Jumper J, Evans R. Highly accurate protein struc-", "  ture prediction with AlphaFold. Nature 596, 583 (2021)."] + want[1:]
        f = book("编号.pdf", [("" if s.startswith("  ") else f"{[0, 1, 1, 2, 3, 4][i + 1]}. ") + s for i, s in enumerate(text_)])
        ok(f"PDF：带编号的 {raw(f)}", raw(f) == want)
        f = book("缩进.pdf", ["Jumper J, Evans R. Highly accurate protein", "  structure prediction with AlphaFold. Nature 596, 583 (2021).", "He K, Zhang X. Deep residual learning for", "  image recognition. CVPR 770 (2016).", "Foo B. A third title that is long enough (2019).", "  Cell B. 1, 2."], 14)
        ok(f"PDF：没有编号、悬挂缩进的 {raw(f)}", [x[:9] for x in raw(f)] == ["Jumper J,", "He K, Zha", "Foo B. A "] and all(w in x for w, x in zip(("2021", "2016", "(2019). Cell B. 1, 2."), raw(f))))
        long = "Smith J, Brown K. Third paper title goes right here. Science. 2021;12:3-4. The authors declare no competing interests and this sentence belongs to the body of the paper which goes on and on for quite a while, in 2020 and later too."
        ok("最后一条后面跟着正文的：截断；正常的长短不动", H.trim(long, 80) == long[:74] and H.trim(long, 200) == long)

        ok("题目忘了加引号、被拆成单词的：接回去；几个编号、几个中文题目不接", [len(H.read(a)[0]) for a in (["Deep", "residual", "learning", "for", "image", "recognition"], ["34265844", "24848744", "31978945"], ["石墨烯的制备", "钙钛矿研究进展", "量子点发光"], [D, "attention is all you need", "deep learning"])] == [1, 3, 3, 3])

        # 五、读不了的，说清楚怎么办
        for name, s, word in (("旧.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"0" * 600, "另存为 .docx"), ("包.zip", {"a.txt": "x"}, "请先解压"), ("坏.docx", b"PK\x03\x04" + b"0" * 50, "打不开"), ("b.rtf", b"{\\rtf1 x}", "RTF")):
            try:
                H.file(put(name, s))
                ok(f"读不了的要说：{name}", False)
            except H.Bad as e:
                ok(f"读不了的要说：{name} {e}", word in str(e))
        q = pymupdf.open()
        q.new_page()
        q.save(os.path.join(d, "扫描.pdf"))
        q.close()
        for a, word in ((os.path.join(d, "扫描.pdf"), "扫描件"), (os.path.join(d, "没有这个.docx"), "找不到文件"), (d, "是一个文件夹")):
            try:
                H.read([a])
                ok(f"读不了的要说：{word}", False)
            except H.Bad as e:
                ok(f"读不了的要说：{word} {e}", word in str(e))
        R, notes = H.read([os.path.join(d, "a.ris"), D, "Attention is all you need"])
        ok(f"文件和直接写的可以混着给 {notes}", [(x["src"], x["no"]) for x in R] == [("a.ris", 1), ("a.ris", 2), ("", 1), ("", 2)] and "读出 2 条" in notes[0])

        # 六、DOI：去掉网址的尾巴、标点；老式的带尖括号
        got = H.dois(f"见 https://www.nature.com/articles/{D[8:]}.pdf，doi:10.1002/(SICI)1097-0258(19980815/30)17:15/16<1661::AID-SIM968>3.0.CO;2-2, 10.1016/S0140-6736(20)30183-5. https://onlinelibrary.wiley.com/doi/full/10.1002/anie.202012345?af=R (10.1101/2020.01.01.123456v2.full.pdf) 10.21203/rs.3.rs-952385/v1 10.1021/ja800073m）和")
        ok(f"DOI 取得干净 {got}", got == ["10.1002/(sici)1097-0258(19980815/30)17:15/16<1661::aid-sim968>3.0.co;2-2", "10.1016/s0140-6736(20)30183-5", "10.1002/anie.202012345", "10.1101/2020.01.01.123456", "10.21203/rs.3.rs-952385/v1", "10.1021/ja800073m"])
        ok("几位作者分得开", [H.people(s) for s in ("Smith A, Jones B", "Jumper, John; Evans, R", "A Smith, B Jones, C Lee", "张三、李四", "Smith J, et al.")] == [["Smith A", "Jones B"], ["Jumper, John", "Evans, R"], ["A Smith", "B Jones", "C Lee"], ["张三", "李四"], ["Smith J"]])
    finally:
        shutil.rmtree(d, ignore_errors=True)


class Shelf:
    """假的论文库：从几条编造的记录里，按条件挑。cr：只有 Crossref 才有的；down：哪一家连不上。"""
    broke, busy, down, wall, rest, stop, store, quota = "", "", {}, {}, {}, None, None, 500

    def __init__(self, W, cr=(), refs=None, off=()):
        self.W, self.cr, self.refs, self.off, self.asked = {w["id"]: w for w in W}, list(cr), refs or {}, off, []

    trouble, thrift, fresh, resting, notes = lambda s: "连不上 OpenAlex", lambda s: "", lambda s: None, lambda s, h: "", lambda s, *a: ""
    text = lambda s, *a, **k: ("", "")

    def dead(self, u):
        return "crossref" in self.off

    def json(self, url, q=None, **k):
        from common import doi_of, flat
        from urllib.parse import unquote
        q = q or {}
        self.asked.append((url, q))
        if "crossref" in url:
            if "crossref" in self.off:
                return None
            d = unquote(url.split("/works/")[1]).lower() if "/works/" in url else ""
            if d:
                return next(({"message": dict(m, reference=self.refs.get(d, []))} for m in self.cr if m["DOI"].lower() == d), {"message": dict(DOI=d, reference=self.refs[d])} if d in self.refs else {})
            s = flat(q.get("query.bibliographic", ""))
            return {"message": {"items": [m for m in self.cr if flat(m["title"][0])[:20] in s]}}
        if "openalex" not in url:
            return None
        if "openalex" in self.off or "额度" in self.off and "/works/doi:" not in url or "引用" in self.off and "cites:" in str(q):      # 额度用完了，按 DOI 取一条的仍然不要钱
            return None
        if "/works/doi:" in url:
            d = unquote(url.split("/works/doi:")[1]).lower()
            return next((dict(w) for w in self.W.values() if doi_of(w["doi"]) == d), {})
        L = list(self.W.values())
        for f in q["filter"].split(","):
            f, v = f.split(":", 1)
            V = [x.strip('"').lower() for x in v.split("|")]
            bib = lambda w, x: str((w.get("biblio") or {}).get(x) or "").lower()
            hit = {"doi": lambda w: doi_of(w["doi"]) in V or str(w["doi"] or "").lower().replace("https://doi.org/", "") in V, "pmid": lambda w: str((w["ids"] or {}).get("pmid")) in V, "title.search": lambda w: "(" in v or any(flat(x) in flat(w["title"]) for x in V), "title_and_abstract.search": lambda w: "stability" in w["title"].lower(),
                   "biblio.volume": lambda w: bib(w, "volume") in V, "biblio.first_page": lambda w: bib(w, "first_page") in V, "publication_year": lambda w: str(w["publication_year"]) in V, "cited_by": lambda w: w["id"][-3:].lower() in self.refs.get("oa", []), "cites": lambda w: w["id"][-3:].lower() in self.refs.get("by", []),
                   "type": lambda w: w["type"] == v, "from_publication_date": lambda w: w["publication_date"] >= v, "to_publication_date": lambda w: w["publication_date"] <= v}[f]
            L = [w for w in L if hit(w)]
        if q.get("sort", "").startswith("cited"):
            L.sort(key=lambda w: -w["cited_by_count"])
        elif q.get("sort"):
            L.sort(key=lambda w: w["publication_date"], reverse=True)
        n = q.get("per-page", 25)
        return dict(results=[dict(w) for w in L[(q.get("page", 1) - 1) * n:][:n]], meta=dict(count=len(L)))


def item(i, title, names, year, j="Test Journal", doi="", vol="", page="", free=True, cited=5, **k):
    """一条编造的论文库记录。"""
    import cite
    m = {"DOI": doi or f"10.1000/t.{i}", "title": [title], "author": [{"name": n} for n in names.split(", ")], "issued": {"date-parts": [[year, 5, 6]]}, "container-title": [j], "volume": vol, "page": page, "is-referenced-by-count": cited}
    return m if not i else cite.made(m, id=f"https://openalex.org/W{i}", open_access={"is_oa": free}, **k)


def library(**k):
    return Shelf([item(11, "Highly accurate protein structure prediction with AlphaFold", "John Jumper, Richard Evans, Demis Hassabis", 2021, "Nature", "10.1038/s41586-021-03819-2", "596", "583", cited=900, ids={"pmid": "34265844"}),
                  item(12, "Deep Residual Learning for Image Recognition", "Kaiming He, Xiangyu Zhang, Jian Sun", 2016, "CVPR", "10.1109/cvpr.2016.90", cited=800),
                  item(13, "Deep Residual Learning for Image Recognition", "Kaiming He, Xiangyu Zhang, Jian Sun", 2015, "arXiv", "10.48550/arxiv.1512.03385", type="preprint", cited=100),
                  item(14, "Crystal structure of the human glucose transporter GLUT1", "Dong Deng, Chao Xu, Nieng Yan", 2014, "Nature", "10.1038/nature13306", "510", "121"),
                  item(15, "Observation of Gravitational Waves from a Binary Black Hole Merger", "B. P. Abbott, R. Abbott", 2016, "Physical Review Letters", "10.1103/physrevlett.116.061102", "116", "061102"),
                  item(16, "钙钛矿太阳能电池稳定性研究进展", "张三, 李四", 2021, "物理学报", "10.7498/aps.70.1"), item(17, "Deep learning", "Yann LeCun, Yoshua Bengio", 2015, "Nature", "10.1038/nature14539", cited=700), item(18, "Deep learning", "Tom Hill, Ann Lee", 2019, "Nature", cited=3), item(19, "Rivers of the north", "Tom Hill, Ann Lee", 2001, "Rivers"),
                  item(29, "An unsigned note on the folding of cells in water", "", 2003, "Tea")],
                 [item(0, "A brand new paper about the folding of small cells", "Ann Lee, Tom Hill", 2026, doi="10.1000/new"), item(0, "Tea", "Ann Lee", 2019, "Tea", doi="10.1000/tea")], **k)


def cites():
    """认参考文献：编号、题目、卷页都认得；抄错的 DOI 指到别的论文上，要按题目找回来；编造的、改过一个词的、作者对不上的，一条都不许当真。"""
    import cite as C
    raws = [("DOI", "10.1038/s41586-021-03819-2"), ("PMID", "PMID: 34265844"), ("arXiv", "https://arxiv.org/abs/1512.03385v2"), ("网址", "https://www.nature.com/articles/nature13306"),
            ("整条", "Jumper J, Evans R, et al. Highly accurate protein structure prediction with AlphaFold. Nature. 2021;596(7873):583-589."), ("断行", "He K, Zhang X, Sun J. Deep residual lear\u00adning for image recog\u00adnition. CVPR 2016."),
            ("DOI 抄错", "He K, Zhang X, Ren S, Sun J. Deep residual learning for image recognition. CVPR 2016. doi:10.1038/nature13306"), ("没写题目", "Abbott, B. P. et al. Phys. Rev. Lett. 116, 061102 (2016)."), ("中文", "张三, 李四. 钙钛矿太阳能电池稳定性研究进展[J]. 物理学报, 2021, 70(1): 12-30."),
            ("只有 Crossref 收了", "10.1000/new"), ("只写题目", "Deep learning"), ("只写了很短的题目", "Rivers of the north."), ("没有登记作者", "An unsigned note on the folding of cells in water. Tea. 2003."), ("题目写错、卷页都对", "Deng D, Xu C, Yan N. Structural basis of sugar transport in the red blood cells. Nature. 2014;510:121-125."), ("作者写错、别的都对", "Brown T, Green S. Highly accurate protein structure prediction with AlphaFold. Nature. 2021;596:583-589."),
            ("编造的", "Zhang Y, Li H. Transformer-guided lipid nanoparticle design for hepatic CRISPR delivery. Nat Biotechnol. 2024;42(3):512-523."), ("改了一个词", "Wang X, Li Y. Deep residual learning for medical image recognition. Nature. 2020;577(7788):89-94."),
            ("题目真、别的全是假的", "Brown T, Green S. Highly accurate protein structure prediction with AlphaFold. Science. 2015;12:3."), ("书", "Montgomery DC. Design and Analysis of Experiments. 9th ed. Hoboken, NJ: Wiley; 2017."), ("查不到的 DOI", "10.9999/nothing.here"), ("新闻网址", "https://www.bbc.com/news"),
            ("DOI 是另一篇、题目也没有", "Foo B, Baz C. Long term storage of green tea leaves in cold rooms. Tea. 2019;1:2. doi:10.1038/nature13306")]
    X = [dict(raw=r, no=i, src="单子.txt") for i, (_, r) in enumerate(raws, 1)]
    ok("论文库都连得上：没有查不成的", C.resolve(library(), X, lambda s: None) == [])
    R = {n: x for (n, _), x in zip(raws, X)}
    for n, w in (("DOI", 11), ("PMID", 11), ("arXiv", 13), ("网址", 14), ("整条", 11), ("断行", 12), ("DOI 抄错", 12), ("没写题目", 15), ("中文", 16), ("只写题目", 17), ("只写了很短的题目", 19), ("没有登记作者", 29), ("题目写错、卷页都对", 14), ("作者写错、别的都对", 11)):
        x = R[n]
        ok(f"认得出：{n} {x['by']} {x['hit'] and x['hit'][0]['id'][-3:]} {x['why'] or ''}", bool(x["hit"]) and x["hit"][0]["id"].endswith(f"W{w}"))
    ok("只有 Crossref 收了的也认得", bool(R["只有 Crossref 收了"]["hit"]) and R["只有 Crossref 收了"]["hit"][0]["id"].startswith("https://openalex.org/X"))
    for n, word in (("编造的", "没有查到"), ("改了一个词", "没有查到"), ("题目真、别的全是假的", ""), ("书", "像是一本书"), ("查不到的 DOI", "这个 DOI 在论文库里查不到"), ("新闻网址", "看不出是哪一篇"), ("DOI 是另一篇、题目也没有", "对应的是另一篇：Crystal structure")):
        ok(f"不许当真：{n} {R[n]['why']}", not R[n]["hit"] and word in (R[n]["why"] or "") and "编造" not in (R[n]["why"] or ""))
    ok("说出最像的是哪一篇 " + str(R["题目真、别的全是假的"]["near"]), "AlphaFold" in (R["题目真、别的全是假的"]["near"] or "") and "作者对不上" in R["题目真、别的全是假的"]["near"])
    ok("一两个词的题目，不拿来说「最像的是」", R["DOI 是另一篇、题目也没有"]["near"] is None)
    ok("按卷号页码认出、题目写得不一样的，提醒用户；本来就没写题目的不啰嗦 " + str(R["题目写错、卷页都对"]["note"]), "按卷号和页码认的是：Crystal structure" in (R["题目写错、卷页都对"]["note"] or "") and not R["没写题目"]["note"])
    ok("DOI 抄错的，提醒用户 " + str(R["DOI 抄错"]["note"]), "写的 DOI 对应的是另一篇：Crystal structure" in (R["DOI 抄错"]["note"] or "") and "已经按题目找到正确的这一篇：Deep Residual Learning for Image Recognition（Kaiming He" in R["DOI 抄错"]["note"])
    ok("同名的不止一篇：取被引用最多的，并提醒 " + str(R["只写题目"]["note"]), "同名的论文不止一篇" in (R["只写题目"]["note"] or "") and "Yann LeCun" in R["只写题目"]["note"])
    ok("只写了很短的题目：认了也要说一声；写全了的不啰嗦 " + str(R["只写了很短的题目"]["note"]), "没有作者、年份可以核对" in (R["只写了很短的题目"]["note"] or "") and not any(R[n]["note"] for n in ("整条", "断行", "中文", "DOI")))
    ok("同一篇的预印本一起收，好多一个下载的地方", {w["id"][-3:] for w in R["DOI 抄错"]["hit"]} == {"W12", "W13"})

    # 连不上的时候：不能说「查不到」
    X = [dict(raw=r) for r in ("10.1000/new", "10.1038/nature13306", "Zhang Y, Li H. Transformer-guided lipid nanoparticle design for hepatic CRISPR delivery. Nat Biotechnol. 2024;42(3):512-523.")]
    bad = C.resolve(library(off=("openalex", "crossref")), X, lambda s: None)
    ok(f"论文库连不上：照实说没查成 {bad} {[x['why'] for x in X]}", "OpenAlex" in bad and all("没有查成" in x["why"] for x in X[:2]) and not any(x["hit"] for x in X))
    X = [dict(raw="Zhang Y, Li H. Transformer-guided lipid nanoparticle design for hepatic CRISPR delivery. Nat Biotechnol. 2024;42(3):512-523.")]
    ok(f"Crossref 歇着：不能说成查不到 {X[0].get('why')}", C.resolve(library(off=("crossref",)), X, lambda s: None) == ["Crossref"] and "没有查成" in X[0]["why"])
    WHO = "World Health Organization. Global tuberculosis report 2023. Geneva: WHO; 2023."
    X = [dict(raw=r) for r in ("Abbott, B. P. et al. Phys. Rev. Lett. 116, 061102 (2016).", WHO, "Montgomery DC. Design and Analysis of Experiments. 9th ed. Hoboken, NJ: Wiley; 2017.")]
    C.resolve(library(off=("openalex",)), X, lambda s: None)
    ok(f"OpenAlex 用不了、只问过 Crossref：说没有查全，不说「可能写错了」 {[x['why'] for x in X]}", "没有查全" in X[0]["why"] and "写错" not in X[0]["why"] and "像是书或者机构的报告" in X[1]["why"] and "像是一本书" in X[2]["why"])
    ok("期刊论文不会被说成机构报告", C.guess(dict(raw="Page MJ, McKenzie JE. The PRISMA 2020 statement: an updated guideline for reporting systematic reviews. BMJ 2021;372:n71.")) == C.NONE)
    X = [dict(raw="10.1000/new")]
    ok("OpenAlex 连不上，DOI 照样能从 Crossref 认出来", C.resolve(library(off=("openalex",)), X, lambda s: None) == ["OpenAlex"] and bool(X[0]["hit"]))
    N = library()
    C.resolve(N, [dict(raw="A title that nobody has ever written about tea. 2019")], lambda s: None, lambda: True)
    ok(f"用户叫停了就不再查 {N.asked}", not N.asked)
    N, X = library(), [dict(raw=f"The folding of small {chr(97 + i // 26)}{chr(97 + i % 26)}ne cells in warm salty water. Tea. 2019") for i in range(100)]
    C.resolve(N, X, lambda s: None, lambda: len(N.asked) > 0)
    ok(f"查到一半叫停：手上这一批问完就停 {len(N.asked)}", len(N.asked) == 1)

    # 联网函数：网站说「没有这一条」和「没连上」要分得开，记在本机的也一样
    import shutil, types, store
    from common import Net
    d = tempfile.mkdtemp()
    n = Net(cache=False)
    n.cache, n.store, n.request = d, store.Store(os.path.join(d, "a.sqlite3")), lambda *a, **k: types.SimpleNamespace(status_code=404, ok=False, headers={})
    u = C.CR + "/10.1000/none"
    a = n.json(u, gone={})
    n.request = lambda *a, **k: None
    ok("没有这一条和没连上，分得开", a == {} and n.json(u, gone={}) == {} and n.json(u) is None and n.json(u + "2", gone={}) is None)
    n.store.close()
    shutil.rmtree(d, ignore_errors=True)

    # 两个题目是不是同一篇
    for a, b, want in (("Vitamin C and the risk of cancer in adults", "Vitamin D and the risk of cancer in adults", False), ("Theory of small cells under pressure, Part I", "Theory of small cells under pressure, Part II", False), ("Effects of 5 mg of the drug on small cells", "Effects of 10 mg of the drug on small cells", False), ("Transmission of the H1N1 virus in small towns", "Transmission of the H5N1 virus in small towns", False), ("Theory of small cells under pressure, Part VII", "Theory of small cells under pressure, Part VIII", False), ("Selection of Th cells in the small tissue", "Selection of Tfh cells in the small tissue", False),
                       ("β-catenin signalling in colon cancer cells", "Beta-catenin signalling in colon cancer cells", True), ("Attention Is All You Need", "Attention is all you need.", True), ("Behaviour of small cells under pressure", "Behavior of small cells under pressure", True), ("Deep learning in tea: a survey of methods", "Deep learning in tea", True),
                       ("Machine learning for early sepsis prediction in rural hospitals", "Machine learning for early sepsis prediction in urban hospitals", False), ("Loss of the gene increases tumour growth in mice", "Loss of the gene decreases tumour growth in mice", False), ("Loss of the gene slows tumour growth in mice", "Loss of the gene slows tumour growth in rats", False),
                       ("Coffee is associated with the risk of cancer", "Coffee is not associated with the risk of cancer", False), ("Supervised learning of small cells under pressure", "Unsupervised learning of small cells under pressure", False), ("Studies of haemoglobin and sulphur in adult cells", "Study of hemoglobin and sulfur in adults cells", True), ("Attention for macihne translation of long texts", "Attention for machine translation of long texts", True),
                       ("男性高血压患者的饮食研究", "女性高血压患者的饮食研究", False), ("钙钛矿太阳能电池稳定性研究", "钙钛矿太阳能电池的稳定性研究", True), ("钙钛矿太阳能电池效率研究", "钙钛矿太阳能电池稳定性研究", False)):
        ok(f"是不是同一个题目：{a} / {b} {C.alike(a, b):.2f}", (C.alike(a, b) >= .9) is want)
    for names, s, want in ((["John Jumper", "Richard Evans"], "Jumper J, Evans R", True), (["John Jumper", "Richard Evans"], "Brown T, Green S", False), (["John Jumper"], "", None), (["张三", "李四"], "张三，李四", True), (["San Zhang"], "张三", None)):
        ok(f"作者对不对得上：{names} / {s} {C.signed(names, s)}", C.signed(names, s) is want)
    for s, want in (("Phys. Rev. Lett. 116, 061102 (2016).", ("116", "061102", 2016)), ("Nature. 2021;596(7873):583-589.", ("596", "583", 2021)), ("物理学报, 2021, 70(1): 12-30.", ("70", "12", 2021)), ("Science 306, 666 (2004)", ("306", "666", 2004)), ("A talk in 2019", None)):
        ok(f"卷、页、年：{s} {C.spot(dict(text=s))}", C.spot(dict(text=s)) == want)
    ok("像什么：学位论文、专利、网页", [w in C.guess(dict(raw=s)) for s, w in (("王五. 某研究[D]. 北京大学, 2019.", "学位论文"), ("一种装置[P]. 中国专利", "专利"), ("某网站[EB/OL]. https://a.cn", "网页"))] == [True] * 3)

    # 合成论文目录：同一条写了两遍的并成一篇，记下从哪儿来的；题目一样、作者不同的短题目不并
    T = lambda how, **k: dict(dict(how=how, name="单子", ids=[], keys=[]), **k)
    Q = dict(raws)
    lost = C.gather(library(off=("openalex",)), T("list", entries=[dict(raw="Abbott, B. P. et al. Phys. Rev. Lett. 116, 061102 (2016).", no=1, src="a.txt"), dict(raw=WHO, no=2, src="a.txt")], files=["a.txt"], notes=[]), lambda s: None)[0]["lost"]
    ok("没有查全的，记着以后要再查", [x["later"] for x in lost] == [True, False])
    L = [dict(raw=Q[n], no=i, src="单子.txt") for i, n in enumerate(("整条", "DOI", "DOI 抄错", "编造的", "书"), 1)]
    who, P, other, miss = C.gather(library(), T("list", entries=L, files=["单子.txt"]), lambda s: None)
    q = {p["oa"]: p for p in P}
    ok(f"清单：重复的并成一篇，写明是第几条 {[(p['from'], p['why']) for p in P]}", set(q) == {"W11", "W12"} and q["W11"]["from"] == "清单第 1、2 条" and q["W11"]["tags"] == ["清单第 1 条", "清单第 2 条"] and "按 DOI 认出" in q["W11"]["why"] and q["W12"]["why"] == "按题目认出" and q["W12"]["from"] == "清单第 3 条" and "对应的是另一篇" in q["W12"]["hint"])
    ok("清单：认出几条、没认出来的是哪几条", who["count"] == 5 and who["read"] == 3 and [(x["no"], x["mark"]) for x in who["lost"]] == [(4, "清单第 4 条"), (5, "清单第 5 条")] and len(who["rows"]) == 5 and not miss)
    ok("几个来历合成一句", C.union(["清单第 3 条", "清单第 17 条", "起点", ""]) == "清单第 3、17 条；起点" and C.union(["「a」清单第 1 条", "「b」清单第 1 条"]) == "「a」清单第 1 条；「b」清单第 1 条")
    who, P, _, _ = C.gather(library(), T("list", entries=[dict(raw="LeCun Y, Bengio Y. Deep learning. Nature. 2015;521:436.", no=1, src=""), dict(raw="Hill T, Lee A. Deep learning. Nature. 2019;1:2.", no=2, src="")]), lambda s: None)
    ok(f"题目一样、作者不同的是两篇 {[p['oa'] for p in P]}", {p["oa"] for p in P} == {"W17", "W18"} and all(p["from"].startswith("你给的：") for p in P))
    ok("没有登记作者的，也合得成", [p["authors"] for p in C.gather(library(), T("list", entries=[dict(raw=Q["没有登记作者"], no=1, src="")]), lambda s: None)[1]] == [[]])
    ok("只有 Crossref 收了的：别拿自己拼的编号去问论文库", [(p["oa"], p["pdf_all"]) for p in C.gather(library(), T("list", entries=[dict(raw="10.1000/new", no=1, src="")]), lambda s: None)[1]] == [("", {})])

    # 往外扩：论文库给的参考文献，加上出版社登记的；引用它的只取前几篇
    refs = {"oa": ["w14"], "by": ["w12", "w15", "w17", "w11"], "10.1038/s41586-021-03819-2": [{"DOI": "10.1038/nature13306"}, {"article-title": "Deep Residual Learning for Image Recognition", "author": "He", "year": "2016"}, {"volume-title": "A book of small things", "author": "Foo", "year": "2001"}]}
    N = library(refs=refs)
    seed = [N.W["https://openalex.org/W11"]]
    who, P, other, miss = C.gather(N, T("around", seed=seed, ids=["W11"], refs=True, cites=True, top=2), lambda s: None)
    F = {p["oa"]: p["from"] for p in P}
    ok(f"往外扩：它引用的两边都取，引用它的只取被引最多的 {F}", F == {"W11": "起点", "W14": "它引用的", "W12": "它引用的；引用它的", "W17": "引用它的"} and who["cites"] == 4 and who["took"] == 2)
    ok(f"往外扩：没认出来的参考文献照实说 {who['refs']} {who['unread']}", who["refs"] == 3 and who["unread"] == ["Foo. A book of small things. 2001"] and any("没有认出来" in o["kind"] for o in other) and not miss)
    N = library(refs=dict(refs, by=refs["by"] + ["w41"]))
    N.W["https://openalex.org/W41"] = item(41, "Highly accurate protein structure prediction with AlphaFold", "John Jumper, Richard Evans, Demis Hassabis", 2021, "Nature", cited=999)
    ok("往外扩：论文库里起点有重复的记录，不算进「引用它的」", [p["from"] for p in C.gather(N, T("around", seed=seed, ids=["W11"], refs=False, cites=True), lambda s: None)[1] if p["title"].startswith("Highly")] == ["起点"])
    ok("往外扩：只要参考文献的，不去查引用它的", [p["oa"] for p in C.gather(library(refs=refs), T("around", seed=seed, ids=["W11"], refs=True, cites=False), lambda s: None)[1] if p["from"] == "引用它的"] == [])
    _, _, _, miss = C.gather(library(refs=refs, off=("openalex",)), T("around", seed=seed, ids=["W11"], refs=True, cites=False), lambda s: None)
    ok(f"往外扩：论文库连不上，不能当成取全了 {miss}", any("目录没取全" in m for m in miss))

    # 论文库今天的额度用完了：出版社登记的参考文献照样逐条去认，引用它的说清楚还没有找；两头都没有的才停下
    import report
    def poor(have, **k):
        N = library(refs=have, off=("额度",))
        N.broke = "额度用完了，约 9 小时后恢复"
        N.cr += [item(0, "Crystal structure of the human glucose transporter GLUT1", "Dong Deng, Chao Xu, Nieng Yan", 2014, "Nature", "10.1038/nature13306"), item(0, "Deep Residual Learning for Image Recognition", "Kaiming He, Xiangyu Zhang, Jian Sun", 2016, "CVPR", "10.1109/cvpr.2016.90")]
        who, P, _, miss = C.gather(N, T("around", seed=seed, ids=["W11"], **k), lambda s: None)
        return who, sorted(p["doi"] for p in P if p["from"] == "它引用的"), miss, report.gist(dict(who=who, papers=P))
    who, D, miss, s = poor(refs, refs=True, cites=False)
    ok(f"额度用完：参考文献照样认，记着论文库没查成 {D} {miss}", D == ["10.1038/nature13306", "10.1109/cvpr.2016.90"] and miss[0] == "OpenAlex" and not any("目录没取全" in m for m in miss) and who["unread"] == ["Foo. A book of small things. 2001"] and "还没有找" not in s)
    who, D, miss, s = poor(refs, refs=True, cites=True)
    ok(f"额度用完：先下参考文献，引用它的说清楚还没有找 {s}", len(D) == 2 and "cites" not in who and not any("目录没取全" in m for m in miss) and "引用它的还没有找（额度用完了，约 9 小时后恢复，到时候把刚才的要求再说一遍，就会接着找）" in s and "引用它的 0 篇" not in s)
    x = {"10.1038/s41586-021-03819-2": [{"DOI": "10.1038/nature13306", "article-title": "Structural biology: Crystal structure of the human glucose transporter GLUT1", "year": "2014"}, {"DOI": "10.1038/nature13306x", "unstructured": "x"}, {"DOI": "10.1038/nature14539", "article-title": "Deep Residual Learning for Image Recognition", "author": "He", "year": "2016"}]}
    N = library(refs=x)
    H = {p["doi"]: p["hint"] for p in C.gather(N, T("around", seed=seed, ids=["W11"], refs=True, cites=False), lambda s: None)[1] if p["from"] == "它引用的"}
    ok(f"往外扩：出版社登记的题目差几个字，不用请用户核对；编号指到别的论文上的，还是说一声 {H}", H.get("10.1038/nature13306") == "" and "写的 DOI 对应的是另一篇" in H.get("10.1109/cvpr.2016.90", ""))
    sub = dict(item(0, "Good tea practice", "Ann Lee, Tom Hill", 2019, "Tea", "10.1000/sub"), subtitle=["Preventing the introduction of bias at the bench"])
    for how, e in (("按编号", dict(raw="", title="Good tea practice: preventing the introduction of bias at the bench", authors=["Lee A"], year=2019, doi="10.1000/sub")), ("按题目", dict(raw="", title="Good tea practice: preventing the introduction of bias at the bench", authors=["Lee A"], year=2019)), ("副标题不一样", dict(raw="", title="Good tea practice: growing better leaves in cold rooms", authors=["Lee A"], year=2019))):
        N = library(off=("额度",))
        N.cr.append(sub)
        C.resolve(N, [e], lambda s: None)
        ok(f"出版社把副标题另外登记的，{how} {e['by']} {e['note']} {e['why']}", bool(e["hit"]) is (how != "副标题不一样") and not e["note"])
    for what, R2, k in (("只要引用它的", refs, dict(refs=False, cites=True)), ("出版社也没有登记参考文献", {}, dict(refs=True, cites=False)), ("登记了也一条都没认出来，还要引用它的", {"10.1038/s41586-021-03819-2": refs["10.1038/s41586-021-03819-2"][2:]}, dict(refs=True, cites=True))):
        ok(f"额度用完：{what}，照旧停下等恢复", any("目录没取全" in m for m in poor(R2, **k)[2]))
    only = poor({"10.1038/s41586-021-03819-2": [{"DOI": "10.1038/nature13306"}]}, refs=True, cites=False)
    ok(f"额度用完：参考文献都认出来了，也要说论文库没查成 {only[1:3]}", only[1] == ["10.1038/nature13306"] and only[2] == ["OpenAlex"])
    _, P, _, miss = C.gather(library(refs=refs, off=("引用",)), T("around", seed=seed, ids=["W11"], refs=True, cites=True), lambda s: None)
    ok(f"往外扩：取引用它的时候断了网，过几分钟就能好，停下重来 {miss}", len(P) > 1 and any("目录没取全" in m for m in miss))
    many = {"10.1038/s41586-021-03819-2": [{"article-title": f"An invented study number {i} on tea in cold rooms", "author": "Foo", "year": "2001"} for i in range(60)]}
    N = library(refs=many, off=("openalex",))
    N.broke = "额度用完了"
    C.gather(N, T("around", seed=seed, ids=["W11"], refs=True, cites=False), lambda s: None)
    ok("额度用完：参考文献再多，也一条一条都去问", sum("query.bibliographic" in (q or {}) for _, q in N.asked) == 60)
    for a, word in (([Q["编造的"]], "没有认出这篇论文"), (["10.1038/nature13306", "10.1038/nature14539"], "这里有 2 篇"), (["没有这个.pdf"], "找不到文件")):
        try:
            C.origin(library(), a, lambda s: None)
            ok(f"起点认不准的，不往下做：{word}", False)
        except C.sheet.Bad as e:
            ok(f"起点认不准的，不往下做：{word} {e}", word in str(e))
    ok("起点：题目也行", C.origin(library(), ["Deep residual learning for image recognition"], lambda s: None)[0][0]["id"].endswith("W12"))

    d = tempfile.mkdtemp()                              # 起点给的是 PDF：查到的那一篇，题目得真的印在上面
    for f, head, w in (("对.pdf", "Highly accurate protein structure prediction with AlphaFold\nJohn Jumper, Richard Evans\nhttps://doi.org/10.1038/s41586-021-03819-2\n", "W11"), ("补充材料.pdf", "Supplementary Information for Highly accurate protein structure prediction with AlphaFold\nJohn Jumper, Richard Evans\n", "W11"), ("题目作者连成一行.pdf", "Highly accurate protein structure prediction with AlphaFold John Jumper, Richard Evans\nHeavy Lab, London\n", "W11"), ("印着别人的 DOI.pdf", "Growing green tea in the cold rooms of the north\nFoo Bar\nSee https://doi.org/10.1038/nature13306\n", ""),
                       ("评别人的.pdf", "Comment on Highly accurate protein structure prediction with AlphaFold\nFoo Bar\n", ""), ("题目差一个词.pdf", "Highly accurate protein structure prediction by AlphaFold\nJohn Jumper, Richard Evans\n", "")):
        pdf(os.path.join(d, f), [head + FILL, FILL + "\nReferences\n1. Deng D, Xu C. Crystal structure of the human glucose transporter GLUT1. Nature 510, 121 (2014).\n2. Foo B. A second title that is long enough. Cell 1, 2 (2019).\n3. Baz C. A third title that is long enough. Cell 3, 4 (2018)."])
        try:
            N = library()
            N.cr.append(item(0, "Highly accurate protein structure prediction with AlphaFold", "John Jumper, Richard Evans", 2021, "Nature", "10.1038/s41586-021-03819-2"))
            W, _, notes = C.origin(N, [os.path.join(d, f)], lambda s: None)
            ok(f"起点是 PDF：认得出，顺便读出它的参考文献 {len(notes)}", bool(w) and W[0]["id"].endswith(w) and len(notes) == 3)
        except C.sheet.Bad as e:
            ok(f"起点是 PDF：{f} {e}", not w and "认不出这个 PDF" in str(e) and ("最像的是：Highly accurate" in str(e) or f[0] not in "评题"))
    import pymupdf
    q, x = pymupdf.open(), 50                           # 题目里有小一号的字（下标、斜体）：挑字最大的，会漏掉它们
    g = q.new_page()
    for t, z in (("Highly accurate protein ", 14), ("structure ", 9), ("prediction with AlphaFold", 14)):
        g.insert_text((x, 60), t, fontsize=z)
        x += pymupdf.get_text_length(t, fontsize=z)
    g.insert_textbox(pymupdf.Rect(50, 80, 550, 800), "John Jumper, Richard Evans\n" + FILL, fontsize=10)
    q.save(os.path.join(d, "有小字.pdf"))
    q.close()
    N = library()
    N.cr.append(item(0, "Highly accurate protein structure prediction with AlphaFold", "John Jumper, Richard Evans", 2021, "Nature", "10.1038/s41586-021-03819-2"))
    try:
        ok("起点是 PDF：题目里有小一号的字，也认得", C.origin(N, [os.path.join(d, "有小字.pdf")], lambda s: None)[0][0]["title"].startswith("Highly accurate protein structure"))
    except C.sheet.Bad as e:
        ok(f"起点是 PDF：题目里有小一号的字，也认得 {e}", False)
    shutil.rmtree(d, ignore_errors=True)
    N = library(refs={"oa": ["w14"]})                   # 出版社没登记参考文献的，用从 PDF 里读出来的
    who, P, _, _ = C.gather(N, T("around", seed=[N.W["https://openalex.org/W11"]], ids=["W11"], refs=True, entries=[dict(raw=Q["编造的"], no=1), dict(raw=Q["没写题目"], no=2), dict(raw=raws[3][1], no=3)]), lambda s: None)
    ok(f"往外扩：出版社没登记的，照 PDF 里读出来的去认 {[p['oa'] for p in P]}", {p["oa"] for p in P} == {"W11", "W14", "W15"} and who["refs"] == 3 and len(who["unread"]) == 1)

    # 按主题：能公开看的排前面，撤稿的不选；AI 说不切题的去掉
    M = [item(20 + i, f"Paper {n} on cell stability", f"A{i} Bee, C{i} Dee", 2024, free=f, cited=c, is_retracted=r, type="review" if i % 2 else "article") for i, (n, f, c, r) in enumerate((("one", False, 5, False), ("two", True, 9, False), ("three", True, 99, True), ("four", True, 1, False), ("five", True, 50, False)))]
    P, total, other = C.topic(Shelf(M), "cell, stability: “x”", n=2)
    ok(f"按主题：公开的在前，撤稿的不选 {[(p['title'][6:10], p['at']) for p in P]}", [(p["title"].split()[1], p["at"]) for p in P] == [("two", 2), ("four", 3), ("five", 4), ("one", 1)] and total == 5 and ["撤稿" in o["kind"] for o in other] == [True])
    ok("按主题：不管公不公开", [p["title"].split()[1] for p in C.topic(Shelf(M), "stability", n=2, any_=True)[0]] == ["one", "two", "four", "five"])
    ok("按主题：按被引、按时间", [p["title"].split()[1] for p in C.topic(Shelf(M), "stability", n=2, sort="cited")[0]] == ["five", "two", "four", "one"])
    N = Shelf(M)
    ok("按主题：只要综述的；检索式里的逗号、冒号去掉；年份写进条件", {p["title"].split()[1] for p in C.topic(N, "cell, stability: x", 2023, 2025, True, 1)[0]} == {"two", "four"} and "title_and_abstract.search:cell stability x,type:review,from_publication_date:2023-01-01,to_publication_date:2025-12-31" == N.asked[0][1]["filter"])
    order = [dict(W=p["W"], **{k: p[k] for k in ("at", "free", "title", "doi", "year", "oa")}) for p in P]
    who, L, other, _ = C.gather(None, T("topic", q="stability", n=2, total=5, order=order, closed=[dict(at=1, title="Paper one on cell stability", doi="", year=2024)], dropped=[2], other=[]), lambda s: None)
    ok(f"按主题：去掉不切题的，按次序取够篇数，更相关但没公开的说一声 {[p['title'] for p in L]}", {p["title"].split()[1] for p in L} == {"two", "five"} and who["passed"] == 1 and any("不切题" in o["kind"] for o in other) and {p["from"] for p in L} == {"相关程度第 2", "相关程度第 4"})
    G = lambda **k: [p["title"].split()[1] for p in C.gather(None, T("topic", **dict(dict(q="x", n=1, total=5, order=order, closed=[], dropped=[], other=[]), **k)), lambda s: None)[0]["spare"]]
    ok(f"按主题：没用上的候选按次序留着当备选，没公开的、去掉了的不留；说了不管公不公开的不用备选 {G()}", G() == ["four", "five"] and G(dropped=[2]) == ["five"] and G(any=True) == [] and G(n=9) == [])
    try:
        C.topic(Shelf(M, off=("openalex",)), "stability")
        ok("按主题：论文库连不上，照实说", False)
    except C.sheet.Bad as e:
        ok("按主题：论文库连不上，照实说", "连不上" in str(e))


def sets():
    """照清单、从一篇论文往外扩、按主题下载：从命令一直走到最后发给用户的话。"""
    import csv, re, shutil, time, types, zipfile, data, fetch, rank, report as R, run, store, works
    from common import read_json, titled, write_json
    top, said, lose, did, ns, join = tempfile.mkdtemp(), [], ["GLUT1"], [], types.SimpleNamespace, os.path.join
    book = store.Store(join(top, "账本.sqlite3"))
    keep = [(run, x, getattr(run, x)) for x in ("TASKS", "PICK", "QUEUE", "LOCK", "DEAD", "RECENT", "TOLD", "say", "kick", "window", "Net")] + [(fetch, x, getattr(fetch, x)) for x in ("s2_batch", "core_batch", "arxiv_batch")] \
        + [(works, "enrich", works.enrich), (data, "reverse", data.reverse), (rank, "load", rank.load), (run.Job, "one", run.Job.one), (R, "MANY", R.MANY)]
    talk = lambda: "\n".join(said)
    args = lambda **k: ns(**dict(dict(plan=None, main=False, have=None, max_mb=None, paper_mb=None, no_data=False, out=join(top, "存"), label=None, refs=False, cites=False, top=None, new=False, drop=[]), **k))
    go = lambda f, **k: (said.clear(), f(args(**k)))
    wait = lambda *b: (said.clear(), did.clear(), run.wait_(ns(dirs=list(b), sec=20)))
    state = lambda b: read_json(run.state_file(b))
    last = lambda b: R.message(state(b), b)             # 网页搜索也做完以后，最后发给用户的话
    at = lambda name: join(top, "存", name)

    def one(self, p, only=None):                        # 假装下载：题目里带「GLUT1」的下不到
        did.append(p["n"])
        os.makedirs(self.stage, exist_ok=True)
        if any(w in p["title"] for w in lose):
            p.update(need=True, got_data=True)
        else:
            f = join(self.stage, f"{p['n']}.pdf")
            open(f, "w").close()
            p.update(file=f, ver="正式版", need=False, role2=True, got_data=True)
            self.put(p)
        self.note(p)

    def words(b):
        with zipfile.ZipFile(join(b, state(b)["doc"])) as z:
            return re.sub(r"<[^>]+>", "", z.read("word/document.xml").decode("utf-8") + z.read("word/header1.xml").decode("utf-8") if "word/header1.xml" in z.namelist() else z.read("word/document.xml").decode("utf-8"))

    def note(name, L):                                  # 一份清单文件
        os.makedirs(os.path.dirname(join(top, name)), exist_ok=True)
        with open(join(top, name), "w", encoding="utf-8") as f:
            f.write("\n".join(L) + "\n")
        return join(top, name)
    AF, GL, HE = "10.1038/s41586-021-03819-2", "10.1038/nature13306", "He K, Zhang X, Ren S, Sun J. Deep residual learning for image recognition. CVPR 2016. doi:10.1038/nature13306"
    FAKE, BOOK = "Zhang Y, Li H. Transformer-guided lipid nanoparticle design for hepatic CRISPR delivery. Nat Biotechnol. 2024;42(3):512-523.", "Montgomery DC. Design and Analysis of Experiments. 9th ed. Hoboken, NJ: Wiley; 2017."
    L = [AF, "Jumper J, Evans R. Highly accurate protein structure prediction with AlphaFold. Nature. 2021;596:583-589.", HE, FAKE, BOOK, GL]
    try:
        for x in ("TASKS", "PICK"):
            setattr(run, x, join(top, x))
        for x in ("QUEUE", "LOCK", "DEAD", "RECENT", "TOLD"):
            setattr(run, x, join(top, "TASKS", x + ".json"))
        net = library()
        net.store = book
        run.say, run.window, run.kick, run.Net = said.append, lambda: False, lambda: not run.queue(), lambda: net
        works.enrich = lambda *a: None
        fetch.s2_batch = fetch.core_batch = fetch.arxiv_batch = data.reverse = lambda *a: {}
        rank.load, run.Job.one = lambda *a, **k: rank.T, one
        rank.T.clear()
        rank.T.update(issn={}, name={"nature": [1, "新锐 1 区", 0]}, ccf={}, conf=[], jif={}, src=["表"], zones=True)

        # 一、照清单：一条命令就接着下载，不问方案、不问是不是这个人
        f, base = note("甲/单子.txt", L), at("单子的论文")
        go(run.list_, items=[f])
        ok("照清单：读完就在后台开始，下一步是 wait " + talk()[:60], "【读出 6 条文献】" in talk() and f"run.py wait \"{base}\"" in talk() and run.queue()[0]["opt"]["tier"] == 4)
        wait(base)
        ok("照清单：还有没下到的，先叫 AI 去网上搜，不急着回复用户", "现在还不要回复用户" in talk() and f"run.py missing \"{base}\"" in talk())
        t = last(base)
        ok("照清单：几条、认出几条、几篇、下到几篇，说得清楚\n" + t, "清单里一共 6 条，认出 4 条（去掉重复的，是 3 篇论文），没认出来 2 条。\n共 3 篇，已下载 2 篇" in t and "有1篇论文没有下载到" in t)
        ok("照清单：没认出来的、DOI 抄错的，请用户核对", "- 清单第 4 条：Zhang Y" in t and "- 清单第 5 条：Montgomery" in t and "像是一本书" in t and "- 清单第 3 条：写的 DOI 对应的是另一篇：Crystal structure" in t)
        ok("照清单：不说「是不是本人」，没有学术成果统计", not any(w in t for w in ("本人", "认定的人", "学术成果", "请选择一种方案")))
        with open(run.rec(base, "清单对账.csv"), encoding="utf-8-sig") as h:
            G = list(csv.reader(h))
        ok(f"清单对账：每一条都有下落 {[r[7] for r in G[1:]]}", [r[0] for r in G[1:]] == [f"清单第 {i} 条" for i in range(1, 7)] and [r[7] for r in G[1:]] == ["已下载"] * 3 + ["没有认出来：论文库里没有查到这一篇：可能是没有收录，也可能是写错了，请自己核对一下", "没有认出来：像是一本书，不是论文", "没有下载到"] and G[1][8] == G[2][8] != G[3][8])
        w = words(base)
        ok("Word 清单：没认出来的单列一节，章节号接得上，作者栏写第一作者", all(x in w for x in ("三、没有认出来的（2 条）", "清单第 1、2 条", "John Jumper 等", "单子的论文下载清单")) and not any(x in w for x in ("作者类型", "学术成果统计")))
        q = next(p for p in state(base)["papers"] if "AlphaFold" in p["title"])
        with open(join(q["dir"], "info.txt"), encoding="utf-8") as h:
            i = h.read()
        ok("info.txt：写明从清单第几条来的", "从哪里来：清单第 1、2 条（" in i and "第一作者 John Jumper" in i and "是不是本人" not in i)

        # 二、同一份清单再来一遍：还在原来的文件夹；同名的另一份、用户自己的同名文件夹，都不混在一起
        go(run.list_, items=[note("甲/单子.txt", L[:5] + ["10.1103/physrevlett.116.061102"])])
        wait(base)
        P = state(base)["papers"]
        ok(f"清单改了一条再来：接着用原来的文件夹，下过的不重下 {did}", sorted(os.listdir(at(""))) == ["单子的论文"] and len(P) == 4 and "共 3 篇，已下载 3 篇" not in talk() and "这一次 3 篇，已下载 3 篇" in talk() and "以前还下载过 1 篇" in talk())
        ok("这一次没列出来的留着，写明是以前的", [p["from"] for p in P if not p["now"]] == ["以前下载的，这一次没有列出来"] and next(p for p in P if not p["now"])["doi"] == GL)
        go(run.list_, items=[note("乙/单子.txt", ["10.1038/nature14539"])])
        os.makedirs(at("丙的论文"))
        open(join(at("丙的论文"), "我自己的.txt"), "w").close()
        go(run.list_, items=[note("乙/丙.txt", ["10.1038/nature14539"])])
        wait(at("单子的论文（2）"), at("丙的论文（2）"))
        ok(f"同名的另一份清单、用户自己的同名文件夹：另外建一个 {sorted(os.listdir(at('')))}", sorted(os.listdir(at(""))) == ["丙的论文", "丙的论文（2）", "单子的论文", "单子的论文（2）"] and os.listdir(at("丙的论文")) == ["我自己的.txt"])

        # 三、直接写 DOI、题目的：都进同一个文件夹，每次只下新给的
        z = at("零散下载的论文")
        go(run.list_, items=[AF, GL])
        wait(z)
        go(run.list_, items=["Rivers of the north"])
        wait(z)
        S = state(z)
        ok(f"零散下载：往同一个文件夹里添，只下新给的，以前没下到的不重试 {did}", len(S["papers"]) == 3 and did == [3] and "这一次 1 篇，已下载 1 篇" in talk() and "以前还下载过 2 篇" in talk() and "GLUT1" not in talk())
        ok("零散下载：只写了短题目的提醒一声；清单文件里三篇都在", "没有作者、年份可以核对" in talk() and all(x in words(z) for x in ("AlphaFold", "GLUT1", "Rivers of the north")))
        done = dict(kind="补充材料", state="已下载", size=1048576)
        ok("零散下载：附件个数只算这一次的", "补充材料 1 个" in R.files_text(dict(S, papers=[dict(use=True, now=x, data=[done]) for x in (True, False)])) and "补充材料 2 个" in R.files_text(dict(S, part=False, papers=[dict(use=True, now=x, data=[done]) for x in (True, False)])))
        go(run.go_, dirs=[z])
        wait(z)
        S = state(z)
        ok("没下到的里面有网站一时不让下的：告诉用户过几个小时再试；别的不说", "接着下载" not in R.reply(S))
        next(p for p in S["papers"] if not p.get("file"))["tried"] = [["出版社网站", "www.x.com", "暂时停用到 06:54（它说这会儿不能下载）"]]
        ok("没下到的里面有网站一时不让下的：告诉用户过几个小时再试 " + R.reply(S)[-80:], "这 1 篇是网站当时连不上，或者这会儿不让下载。过几个小时对 AI 说「接着下载」" in R.reply(S) and "其中 1 篇是网站" in R.reply(dict(S, papers=S["papers"] + [dict(next(p for p in S["papers"] if not p.get("file")), tried=[])])))
        ok(f"说「接着下载」：以前没下到的再试一遍 {did}", len(did) == 3 and "共 3 篇，已下载 2 篇" in last(z) and "以前还下载过" in last(z))
        go(run.list_, items=[FAKE])
        wait(z)
        ok("一条都没认出来：直接告诉用户，以前下的不动", "一共给了 1 条，认出 0 条" in talk() and "没有查到这一篇" in talk() and len(state(z)["papers"]) == 3)
        go(run.list_, items=[FAKE, BOOK], out=join(top, "空"))
        wait(join(top, "空", "零散下载的论文"))
        ok("新文件夹里一条都没认出来：给出要发给用户的话\n" + talk(), "【一篇都没有认出来】" in talk() and "像是一本书" in talk() and not run.queue())
        try:
            go(run.list_, items=[join(top, "没有这个.docx")])
            ok("清单文件找不到：退出码 3，说清楚", False)
        except SystemExit as e:
            ok("清单文件找不到：退出码 3，说清楚", e.code == 3 and "找不到文件" in talk())

        # 四、往外扩：到了问方案的篇数，照旧请用户选
        net.refs.update({"oa": ["w12", "w14", "w15"], "by": ["w17", "w18"], AF: [{"DOI": "10.1109/cvpr.2016.90"}, {"unstructured": BOOK}]})
        go(run.around_, items=[AF], cites=True, refs=True, label="AF 前后")
        ok("往外扩：先说起点是哪一篇", "【起点论文】Highly accurate protein structure prediction with AlphaFold（John Jumper，Nature，2021）" in talk())
        a = at("AF 前后的论文")
        wait(a)
        ok("往外扩：各来几篇、没认出几条，说得清楚\n" + last(a)[:600], "它引用的 3 篇（参考文献一共 3 条，有 1 条没认出来，多半是书、网页、软件），引用它的 2 篇，连它自己一共 6 篇" in last(a) and "共 6 篇，已下载 5 篇" in last(a))
        R.MANY = 3
        go(run.around_, items=[AF], refs=True, label="只要引用的")
        wait(at("只要引用的的论文"))
        ok("往外扩：篇数到了界线，照旧请用户选方案\n" + talk(), "请选择一种方案" in talk() and not did and "引用它的" not in talk() and "主要作者" not in talk())
        go(run.go_, dirs=[at("只要引用的的论文")], plan="1")
        wait(at("只要引用的的论文"))
        ok("选了方案1：只下载那几篇", "选中 2 篇，已下载 1 篇" in last(at("只要引用的的论文")))
        R.MANY = 200
        net.off = ("openalex",)
        k = run.ticket(dict(kind="set", how="around", name="断网", seed=[net.W["https://openalex.org/W11"]], ids=["W11"], keys=["W11"], refs=True, cites=True))
        try:
            run.do_plan(dict(mode="plan", base=at("断网的论文"), pick=k, label="断网"), None)
            ok("往外扩：论文库连不上，不能当成取全了往下做", False)
        except SystemExit as e:
            ok("往外扩：论文库连不上，不能当成取全了往下做", "没有列全" in str(e.code) and not os.path.exists(run.state_file(at("断网的论文"))))
        net.off, net.broke = ("额度",), "OpenAlex（论文库）今天的额度用完了，约 9 小时后恢复"
        try:
            run.do_plan(dict(mode="plan", base=at("没额度的论文"), pick=k, label="没额度", opt=dict(role="all", tier=None, data=False, max_mb=100, tries=2)), None)
            m = state(at("没额度的论文"))["miss"]
        except SystemExit as e:
            m = [str(e.code)]
        ok(f"额度用完：照样往下做，同一句话不说两遍 {m}", m == [net.broke + "，恢复以后让 AI 重新列一次目录可以补齐"])
        net.off, net.broke = (), ""

        # 五、按主题：先列候选，AI 去掉不切题的，取够篇数
        net.W = {w["id"]: w for w in [item(30 + i, f"Paper {n} on cell stability", f"A{i} Bee, C{i} Dee", 2024, free=n != "one") for i, n in enumerate(("one", "two", "three", "four"))]}
        go(run.topic_, query=["'cell", "stability'"], n=2, since=2023, until=None, review=False, any=False, sort="relevant", label="细胞稳定性")
        k = re.search(r"编号 (S\w{6})", talk())[1]
        ok("检索式被命令提示符拆成几截的：接回去，去掉单引号", read_json(join(top, "PICK", k + ".json"))["q"] == "cell stability")
        ok("按主题：候选列出来，没公开的排在后面、写明\n" + talk(), "1|2024|5|Test Journal|Paper two on cell stability\n" in talk() and "4|2024|5|Test Journal|Paper one on cell stability|没有公开" in talk() and f"run.py plan {k}" in talk())
        go(run.plan_, picks=[k], since=None, until=None, drop=[2])
        ok("按主题：去掉不切题的，直接下载", "下载 2 篇（去掉了 1 篇不切题的）" in talk())
        wait(at("细胞稳定性的论文"))
        ok("按主题：汇报里写查到多少、略过了几篇没公开的\n" + talk()[:500], "按主题选出 2 篇（论文库里一共查到约 4 篇，挑的是最相关的；另有 1 篇排得更靠前，可是没有公开全文，没有选）。" in talk() and sorted(p["title"].split()[1] for p in state(at("细胞稳定性的论文"))["papers"]) == ["four", "two"])
        ok("篇数不多的，写出下到的是哪几篇", "- others：2 篇\n  - Paper two on cell stability (Test Journal, 2024)\n  - Paper four on cell stability (Test Journal, 2024)\n" in talk())

        def topic(name, n, bad, **k):                   # bad：题目里带这些字的下不到
            lose[:] = bad
            go(run.topic_, **dict(dict(query=["cell", "stability"], n=n, since=2023, until=None, review=False, any=False, sort="relevant", label=name), **k))
            go(run.plan_, picks=[re.search(r"编号 (S\w{6})", talk())[1] if talk() else ""], since=None, until=None)
            wait(at(name + "的论文"))
            return state(at(name + "的论文"))
        S = topic("补一篇", 2, ["Paper two"])
        ok(f"按主题：没下到的，从候选里按次序补上，补够为止 {did}", did == [1, 2, 3] and [p["title"].split()[1] for p in sorted(S["papers"], key=lambda p: p["n"])] == ["two", "three", "four"])
        ok("按主题：补过的说清楚；篇数够了就直接回复用户，不再逐篇去网上搜\n" + talk()[:700], "按主题选出 3 篇（要 2 篇，有没下到的，又从候选里补了 1 篇；" in talk() and "共 3 篇，已下载 2 篇" in talk() and "【回复用户】" in talk() and "run.py missing" not in talk() and "有1篇论文没有下载到" in talk())
        S = topic("差几篇", 1, ["Paper two"])
        ok(f"按主题：差几篇补几篇，不多下 {did}", did == [1, 2] and len(S["papers"]) == 2 and len(S["who"]["spare"]) == 1)
        S = topic("再补", 1, ["Paper two", "Paper three"])
        ok(f"按主题：补上的也没下到，就再往后补 {did}", did == [1, 2, 3] and "要 1 篇，有没下到的，又从候选里补了 2 篇" in talk() and "共 3 篇，已下载 1 篇" in talk())
        lose[:] = ["Paper three", "Paper four"]
        go(run.plan_, picks=[re.search(r"编号 (S\w{6})", (go(run.topic_, query=["cell", "stability"], n=1, since=2023, until=None, review=False, any=False, sort="relevant", label="再补")[1], talk())[1])[1]], since=None, until=None, drop=[1])
        S = (wait(at("再补的论文")), state(at("再补的论文")))[1]
        ok(f"按主题：同一个文件夹里已经有的，不当备选 {did}", did == [2] and sorted(p["title"].split()[1] for p in S["papers"]) == ["four", "three"])
        S = topic("不够补", 2, ["Paper two", "Paper three", "Paper four"])
        ok(f"按主题：候选用完了还不够，照旧去网上搜 {did}", did == [1, 2, 3] and "run.py missing" in talk() and not S["who"]["spare"] and "三篇" not in talk())
        S = topic("不管公开", 2, ["Paper two"], any=True)
        ok(f"按主题：说了不管公不公开的，不另外补 {did}", did == [1, 2] and len(S["papers"]) == 2)
        S = topic("剩下的", 1, [])
        with open(run.rec(at("剩下的的论文"), "没收的记录.csv"), encoding="utf-8-sig") as h:
            G = [r for r in csv.reader(h) if "没有用上" in r[0]]
        ok("没用上的候选列在「没收的记录」里", [r[1].split()[1] for r in G] == ["three", "four"])
        lose[:] = ["GLUT1"]
        try:
            go(run.plan_, picks=[k], since=None, until=None, drop=[1, 2, 3, 4])
            ok("候选全去掉了：不往下做", False)
        except SystemExit as e:
            ok("候选全去掉了：不往下做", "没有可以下载的" in str(e.code) and not run.queue())

        # 六、认到一半叫停、时间用完
        net = library()
        net.store, plain_ = book, net.json
        run.Net = lambda: net
        s = at("停一停的论文")

        def stopping(url, q=None, **k):
            write_json(run.rec(s, "停止"), dict(task=run.queue()[0]["name"]))
            return plain_(url, q, **k)
        net.json = stopping
        go(run.list_, items=[note("停一停.txt", L)])
        wait(s)
        ok("认到一半叫停：停下，不接着下载", "已按要求停下" in talk() and not run.queue() and not did and not os.path.exists(run.state_file(s)))
        net.json = plain_
        k = run.ticket(dict(kind="set", how="list", name="到点", entries=[dict(raw=FAKE, no=1, src="到点.txt")], keys=["x"], files=["到点.txt"], notes=[]))
        ok("这一段时间用完了：先放下，下次接着做", run.do_plan(dict(mode="plan", base=at("到点的论文"), pick=k, label="到点"), None, time.time() - 1) is None)
        go(run.list_, items=[join(top, "停一停.txt")])
        wait(s)
        ok("重新运行同一条命令：接着做完", "共 3 篇，已下载 2 篇" in last(s))
        ok("给的是论文、文稿的，叫「某某的参考文献」；专门列清单的，照文件名", [run.called(x) for x in ("我的毕业论文.docx", "nature13306.PDF", "参考文献.docx", "my_refs.pdf", "Preferred.pdf", "第一章.xlsx", "a.b.txt")] == ["我的毕业论文的参考文献", "nature13306的参考文献", "参考文献", "my_refs", "Preferred的参考文献", "第一章", "a.b"])
        ok("名字本来就以「论文」「文献」「综述」结尾的，不再加「的论文」", [titled(x) for x in ("张三", "毕业论文参考文献", "钙钛矿综述", "引用某某的论文")] == ["张三的论文", "毕业论文参考文献", "钙钛矿综述", "引用某某的论文"])
    finally:
        for o, x, v in keep:
            setattr(o, x, v)
        book.close()
        shutil.rmtree(top, ignore_errors=True)


def vaults():
    """记录不放在结果文件夹里：旧版本的「_记录」自动搬走，用户自己放在里面的不动；结果文件夹搬了家、改了名、复制了一份、删掉重来，都认得对。"""
    import json, shutil, common, report as R, run, zipfile
    from common import rec, vault, write_json, read_json
    if os.name == "nt":                                 # 后台进程不能弹出黑窗口：要用「不显示窗口」，不能用「不带控制台」
        F, real = [], common.subprocess.Popen
        try:
            common.subprocess.Popen = lambda *a, **k: F.append(k["creationflags"]) or type("P", (), {"pid": 0})()
            common.spawn(["x"])
        finally:
            common.subprocess.Popen = real
            common.KIDS.pop(0, None)
        ok("后台进程不弹出黑窗口", F and all(f & 0x08000000 and not f & 0x8 for f in F))
    top = tempfile.mkdtemp()
    J, a = os.path.join, os.path.join(top, "甲的论文")
    os.makedirs(os.path.join(common.HOME, "记录"), exist_ok=True)
    before = set(os.listdir(os.path.join(common.HOME, "记录")))
    try:
        def put(*x, s="x"):
            os.makedirs(os.path.dirname(J(*x)), exist_ok=True)
            with open(J(*x), "w", encoding="utf-8") as f:
                f.write(s)
            return J(*x)
        paper = lambda i, *d: dict(n=i, title=f"t{i}", dir=J(a, *d, f"p{i}"), file=put(a, *d, f"p{i}", "x.pdf"))
        S = dict(layout=2, papers=[paper(1, "others"), paper(2, "_记录", "待核"), paper(3, "_记录", "没下到正文")])
        for f in ("任务.json", "进度.json", "打听.json"):
            put(a, "_记录", f, s="{}")
        put(a, "_记录", "论文清单.csv"), put(a, "_记录", "日志.txt"), put(a, "_记录", "状态.json", s=json.dumps(S))
        mine = put(a, "_记录", "我的笔记.txt")
        s = run.state(a)
        ok("8.2 的「_记录」搬到用户主目录，里面论文的位置跟着改；用户自己放的文件不动", os.listdir(J(a, "_记录")) == ["我的笔记.txt"] and vault(a).startswith(common.HOME) and all(os.path.isfile(p["file"]) for p in s["papers"]) and s["papers"][1]["file"] == rec(a, J("待核", "p2", "x.pdf")) and s["papers"][0]["file"] == J(a, "others", "p1", "x.pdf") and os.path.isfile(rec(a, "论文清单.csv")))
        os.remove(mine), run.Job(a, dict(s, who=dict(kind="org")), None).sweep()
        ok("空了的「_记录」去掉", not os.path.exists(J(a, "_记录")))

        def sheet(b):
            with zipfile.ZipFile(J(b, "甲的论文下载清单(必看).docx"), "w") as z:
                z.writestr("docProps/core.xml", f"<dc:identifier>DaoPaperDownload:{os.path.basename(rec(b))}</dc:identifier>")
        sheet(a)
        k, b, c = vault(a), J(top, "搬走了"), J(top, "复制的")
        os.rename(a, b)
        s = run.state(b)
        ok("结果文件夹改了名、搬了家：记录还是那一份，接得上", vault(b) == k and s["papers"][0]["file"] == J(b, "others", "p1", "x.pdf") and s["papers"][1]["file"] == J(k, "待核", "p2", "x.pdf"))
        shutil.copytree(b, c)
        s = run.state(c)
        ok("复制了一份：记录也复制一份，两边各管各的", vault(c) not in (k, "") and vault(b) == k and s["papers"][0]["file"] == J(c, "others", "p1", "x.pdf") and s["papers"][1]["file"] == J(vault(c), "待核", "p2", "x.pdf") and os.path.isfile(s["papers"][1]["file"]))
        common._SEEN.clear()
        ok("换一个进程再看，还是这样", vault(c) not in (k, "") and vault(b) == k and len(set(os.listdir(os.path.dirname(k))) - before) == 4)
        w = dict(kind="person", orcid="", ids=["A9"])
        ok("原来的位置又从头来：不接着用搬走的那份记录", run.base_of(top, "甲", w, "") == a and vault(a) != k and not run.state(a) and vault(b) == k)
        os.makedirs(rec(a)), write_json(rec(a, "状态.json"), dict(S, who=w))
        os.makedirs(a)
        try:
            shutil.rmtree(a)
            run.load(a)
            ok("结果文件夹被删掉了，就说没有记录", False)
        except SystemExit as e:
            ok("结果文件夹被删掉了，就说没有记录", "没有下载记录" in str(e.code))
        ok("8.2 留下的后台还没停时，一次没搬完的下次接着搬", common._MINE.fullmatch("状态.json.12.34.tmp") and not common._MINE.fullmatch("论文清单 我改过的.csv"))
        old = J(top, "丁的论文")                          # 状态文件正被占着，搬不动
        put(old, "_记录", "状态.json", s=json.dumps(S))
        keep, common.shift = common.shift, lambda x, y: False
        try:
            ok("搬不动的先复制一份用着", len(run.state(old)["papers"]) == 3 and os.path.isfile(J(old, "_记录", "状态.json")))
        finally:
            common.shift = keep
        real, n = os.rename, []

        def far(x, y):                                  # 两个盘之间不能直接改名
            if not str(x).endswith(".part"):
                n.append(1)
                raise OSError(18, "Invalid cross-device link")
            return real(x, y)
        d1, d2 = J(top, "盘一", "p"), J(top, "盘二")
        put(d1, "sub", "x.txt", s="内容"), os.makedirs(d2)
        os.rename = far
        try:
            good = common.shift(d1, J(d2, "p"))
        finally:
            os.rename = real
        ok("结果在 D 盘、记录在 C 盘：完整复制过去再删原来的", good and n and not os.path.exists(d1) and open(J(d2, "p", "sub", "x.txt"), encoding="utf-8").read() == "内容" and os.listdir(d2) == ["p"])
        ok("清单的名字：太长的截短，怪字符换掉", R.doc_name(dict(who=dict(name="盛斌"))) == "盛斌的论文下载清单(必看).docx" and R.doc_name(dict(who=dict(name="a/b:c")), top).startswith("a-b - c的论文") and len(J("C:\\" + "长" * 170, R.doc_name(dict(label="题" * 200, who={}), "C:\\" + "长" * 170))) < 250)
    finally:
        shutil.rmtree(top, ignore_errors=True)


def who_did():
    """没有正文的论文，从 PMC 的数据和期刊网页上看本人是不是通讯作者、共同第一作者；没有写的不猜。"""
    import authors as U, stats, report as R
    from who import Name
    A = ["Anna Bell", "Carl Dorn", "Eva Falk", "Gina Hall"]
    see = lambda h, i, L=A: U.tell(U.words_of(h), Name("", [L[i]]), i, L, h)
    ok("按名字写的：通讯作者、贡献相同", [see("<h3>Contributions</h3><p>These authors contributed equally: Anna Bell, Carl Dorn.</p><p>Correspondence to <a>Carl Dorn</a> or Gina Hall.</p>" + "".join(f"<li>{a}</li>" for a in A), i) for i in range(4)] == [(False, False), (True, True), (False, False), (True, False)])
    star = "<div>Anna Bell<sup>1,†</sup>, </div><div>Carl Dorn<sup>1,†</sup></div><div>Eva Falk<sup>2</sup></div><div>Gina Hall<sup>2,*</sup></div>"
    ok("只写了记号是什么意思的：看名字后面有没有这个记号", [see(star + "<p>* Author to whom correspondence should be addressed.</p><p>† These authors contributed equally to this work.</p>", i) for i in range(1, 4)] == [(False, True), (False, False), (True, False)])
    ok("MDPI：记号的意思写在网页脚本里", [see(star + '<script>["Author to whom correspondence should be addressed.","*","These authors contributed equally to this work."]</script>', i) for i in range(1, 4)] == [(False, True), (False, False), (True, False)])
    ok("Springer Nature：作者名字旁边的信封", [see("".join(f'<a data-author-search="{a}"' + ' data-corresp-id="c1"' * (a == "Eva Falk") + f">{a}</a>" for a in A), i)[0] for i in (1, 2)] == [False, True])
    plos = "".join(f'<div><a>{a} ,</a><p>Contributed equally to this work with: Anna Bell, Carl Dorn</p>' * (k < 2) + f"<div><a>{a}</a>" * (k > 1) + f'<p id="authCorresponding-{k}">* E-mail: x@y.org</p>' * (k == 3) + "</div>" for k, a in enumerate(A))
    ok("PLOS：每位作者一个小框", [see(plos, i) for i in range(1, 4)] == [(False, True), (False, False), (True, False)])
    ok("中间名缩写带不带点都认；网页上没有本人、什么都没写的，不猜", see("<p>Correspondence to Ryan D. Kibler</p>", 1, ["Anna Bell", "Ryan D Kibler"])[0] is True and see("<p>Correspondence to Someone</p>", 1) == see("<p>Correspondence to Anna Bell</p>", 1) == (None, None) and see("<p>Anna Bell, Carl Dorn</p><p>E-mail: support@site.org</p>", 1) == (None, None))
    x = lambda k, a, b, more="", ref="": f'<contrib contrib-type="author"{more}><name><surname>{b}</surname><given-names>{a}</given-names></name>{ref}</contrib>'
    xml = "<article-meta><contrib-group>" + x(0, "Anna", "Bell", ' equal-contrib="yes"') + x(1, "Carl", "Dorn", ' equal-contrib="yes"') + x(2, "Eva", "Falk") + x(3, "Gina", "Hall", ref='<xref ref-type="corresp" rid="c1"/>') + '</contrib-group><author-notes><corresp id="c1">g@h.org</corresp></author-notes></article-meta>'
    ok("PMC 的数据", [U.jats(xml, Name("", [A[i]]), i, A) for i in range(4)] == [(False, False), (False, True), (False, False), (True, False)] and U.jats("<x/>", Name("", [A[1]]), 1, A) == (None, None))
    asked, net = [], type("N", (), dict(text=lambda self, u, **k: (asked.append(u), ("<p>Correspondence to Carl Dorn</p><p>Eva Falk</p>", u) if "/yes" in u else ("", "网站拒绝"))[1]))()
    p = lambda i, d, **k: dict(dict(paper(n=i, status="确认", role=[], role2=False, maybe=True, nauth=4, ncorr=0, authors=A, doi="10.1/" + d)), **k)
    P = [p(1, "yes1", me=1), p(2, "yes2", me=1, role2=True), p(3, "no", me=1), p(4, "yes3", me=1, role=["第一作者"]), p(5, "no2", me=3), p(6, "yes4", me=1, status="待核"), p(7, "yes5", me=2)]
    n = [U.settle(net, [q], Name("", [A[q["me"]]])) for q in P]
    ok(f"只查没看过正文的、确认是本人的 {n}", n == [1, 0, 0, 0, 0, 0, 1] and P[0]["role"] == ["通讯作者"] and P[0]["web"] and P[6]["role"] == [] and not R.unknown(P[0]) and R.role_text(P[6]).startswith("其它作者") and len(asked) == 4)
    r, tips = stats.rows(dict(papers=P, who=dict(kind="person")))
    r = dict(r)
    ok(f"普通合作署名：查清的、排在中间的都算进去，末位没写清的不算，说明白有几篇是按位置算的 {r} {tips}", r["普通合作署名论文"] == "3篇" and r["通讯作者论文"] == "1篇" and any("有 1 篇没有看到作者分工的原文" in t for t in tips) and any("有 1 篇排在最后一位" in t for t in tips))
    halt = [U.settle(net, [p(8, "yes8", me=1)], Name("", [A[1]]), lambda: True)]
    ok("用户叫停了就不再查", halt == [0])


def main():
    setup_console()
    import common, shutil
    common.HOME = tempfile.mkdtemp()                    # 测试里的记录不往用户的主目录里写
    for f in (names, people, mates, crowd, twin, meets, quota, broken, check, rules, misc, tiers, public, folders, vaults, who_did, listing, manual, system, renew, naming_, verify, belongs, counts, attach, resume, flow, thrifty, zonejs, walls, guards, sheets, cites, sets):
        try:
            f()
        except Exception as e:
            BAD.append(f.__name__)
            print(f"  ✗ {f.__name__} 出错：{type(e).__name__} {e}")
    shutil.rmtree(common.HOME, ignore_errors=True)
    print("自检通过" if not BAD else f"自检有 {len(BAD)} 项没过")
    sys.exit(1 if BAD else 0)


if __name__ == "__main__":
    main()
