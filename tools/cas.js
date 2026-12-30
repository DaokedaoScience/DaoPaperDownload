/*
 * 查一本期刊（或者一篇论文）在中科院期刊分区表里是几区。
 * Copyright 2026 道可道Science · https://github.com/DaokedaoScience/DaoPaperDownload
 * SPDX-License-Identifier: Apache-2.0
 *
 * 分区表有版权，所以这个文件里一条分区数据都没有：运行时现去查，查到的只放在内存里，不存盘。
 * 网页、Node 18 以上、油猴脚本、浏览器插件里都能用，不依赖别的包。
 *
 *   const { casZone, casZones } = require("./cas.js");     // 网页里写 <script src="cas.js"></script>，直接用 casZone
 *   await casZone("Physical Review Letters");              // 刊名；常见的缩写也认：Phys. Rev. Lett.、PNAS
 *   await casZone("0031-9007");                            // 刊号（ISSN）
 *   await casZone("10.1038/s41586-020-2649-2");            // 论文的 DOI，或者带 DOI 的网址：先查它发表在哪本期刊
 *   await casZones(["Nature", "Cell", "0140-6736"]);       // 一次查很多个，表只下载一次
 *
 * 返回：{ found: true, zone: 1, area: "物理与天体物理", top: true, year: 2025, journal: "…", issn: ["…"], subs: [{ name: "…", zone: 1 }],
 *         folder: "Top5%（1区）", text: "中科院 1 区（物理与天体物理，2025 年版，Top 期刊）", source: "…" }
 * 按缩写认出来的，另有 guess: true，请核对一下 journal 是不是你要的那本。
 * 查不到时 found 是 false、zone 是 0，text 里写着为什么；名字像的几本写在 maybe 里。
 *
 * 命令行里也能用：node cas.js "Nature Communications" 0092-8674 10.1126/science.1197258      （加 --json 输出原始结果）
 *
 * 第二个参数是选项，都可以不写：
 *   table   你自己有的分区表：CSV 文字，或者它的网址（可以写好几个，挨个试）。表头里要有刊名或 ISSN、大类、大类分区；写了就只查它
 *   key     你自己的 easyScholar 密钥：公开的表里没有的期刊，再去那里查
 *   fetch   你自己的联网函数，用法和标准的 fetch 一样（油猴脚本要跨域时，用 GM_xmlhttpRequest 包一个）
 *
 * 中科院文献情报中心 2026 年 3 月宣布不再更新分区表，2025 年版是最后一版，所以先查 2025 年版，没有的再查往年的。
 * 默认用的是第三方整理的公开表（ShowJCR），不是官方发布的文件；要用在正式场合，请以学校图书馆提供的为准。
 */
(function (root, make) {
  const lib = make();
  if (typeof module === "object" && module.exports) {
    module.exports = lib;
    if (typeof require === "function" && require.main === module) lib.main(process.argv.slice(2));
  } else {
    root.casZone = lib.casZone;
    root.casZones = lib.casZones;
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";
  const YEARS = [2025, 2023, 2022, 2021];
  const FROM = ["https://raw.githubusercontent.com/hitfyd/ShowJCR/master/", "https://fastly.jsdelivr.net/gh/hitfyd/ShowJCR@master/", "https://cdn.jsdelivr.net/gh/hitfyd/ShowJCR@master/"];
  const urls = (year) => FROM.map((u) => u + encodeURI(`中科院分区表及JCR原始数据文件/FQBJCR${year}-UTF8.csv`));
  const FOLDER = { 1: "Top5%（1区）", 2: "Top5%~20%（2区）", 3: "Top20%~50%（3区）", 4: "others" };
  const ISSN = /^\d{4}-\d{3}[\dX]$/i;
  const loaded = new Map(); // 年份或网址 → 整理好的表，这次运行里只下载一次
  // 改过名的期刊：分区表里只有现在的刊名（和 rank.py 里的是同一份）
  const RENAMED = `
Proceedings of the National Academy of Sciences > Proceedings of the National Academy of Sciences of the United States of America
Nature Structural Biology > Nature Structural & Molecular Biology
Angewandte Chemie > Angewandte Chemie International Edition
Chemistry & Biology > Cell Chemical Biology
Molecular Medicine Today > Trends in Molecular Medicine
European Journal of Biochemistry > FEBS Journal
Journal of Physics A Mathematical and General > Journal of Physics A Mathematical and Theoretical
Acta Crystallographica Section D Biological Crystallography > Acta Crystallographica Section D Structural Biology
Acta Crystallographica Section F Structural Biology and Crystallization Communications > Acta Crystallographica Section F Structural Biology Communications
Physical Review Special Topics - Accelerators and Beams > Physical Review Accelerators and Beams
Journal of Materials Chemistry > Journal of Materials Chemistry A
Journal of the Chemical Society Chemical Communications > Chemical Communications
Journal of the Chemical Society Dalton Transactions > Dalton Transactions
Journal of the Chemical Society Perkin Transactions 1 > Organic & Biomolecular Chemistry
Journal of the Chemical Society Faraday Transactions > Physical Chemistry Chemical Physics
Chinese Science Bulletin > Science Bulletin
Science in China Series A Mathematics > Science China Mathematics
Science in China Series B Chemistry > Science China Chemistry
Science in China Series C Life Sciences > Science China Life Sciences
Science in China Series D Earth Sciences > Science China Earth Sciences
Science in China Series E Technological Sciences > Science China Technological Sciences
Science in China Series F Information Sciences > Science China Information Sciences
Science in China Series G Physics Mechanics and Astronomy > Science China Physics Mechanics & Astronomy
Chinese Physics > Chinese Physics B
High Energy Physics and Nuclear Physics > Chinese Physics C
Frontiers of Physics in China > Frontiers of Physics
Acta Botanica Sinica > Journal of Integrative Plant Biology
Economics of Transition > Economics of Transition and Institutional Change
International Journal of Andrology > Andrology
Journal of Andrology > Andrology
Arthritis & Rheumatism > Arthritis & Rheumatology
Archives of Internal Medicine > JAMA Internal Medicine
Archives of General Psychiatry > JAMA Psychiatry
Archives of Neurology > JAMA Neurology
Archives of Surgery > JAMA Surgery
Archives of Dermatology > JAMA Dermatology
Archives of Ophthalmology > JAMA Ophthalmology
Archives of Pediatrics & Adolescent Medicine > JAMA Pediatrics
Archives of Otolaryngology-Head & Neck Surgery > JAMA Otolaryngology-Head & Neck Surgery
IEEE Transactions on Systems Man and Cybernetics Part A Systems and Humans > IEEE Transactions on Systems Man Cybernetics-Systems
IEEE Transactions on Systems Man and Cybernetics Part B Cybernetics > IEEE Transactions on Cybernetics
IEEE Transactions on Systems Man and Cybernetics Part C Applications and Reviews > IEEE Transactions on Human-Machine Systems
IEEE Transactions on Information Technology in Biomedicine > IEEE Journal of Biomedical and Health Informatics
`;
  // 只看首字母看不出是哪一本的习惯叫法
  const NICK = {
    PNAS: "Proceedings of the National Academy of Sciences", JACS: "Journal of the American Chemical Society", NEJM: "New England Journal of Medicine", JBC: "Journal of Biological Chemistry", NAR: "Nucleic Acids Research", JMB: "Journal of Molecular Biology",
    PRL: "Physical Review Letters", PRX: "Physical Review X", PRA: "Physical Review A", PRB: "Physical Review B", PRC: "Physical Review C", PRD: "Physical Review D", PRE: "Physical Review E", TPAMI: "IEEE Transactions on Pattern Analysis and Machine Intelligence",
  };

  // 刊名只留字母、数字、汉字来比：大小写、空格、标点、and、&、the 都不算
  const flat = (s) => String(s || "").normalize("NFKD").toLowerCase().replace(/[^a-z0-9\u0370-\u03ff\u4e00-\u9fff]+/g, "");
  const name = (s) => flat(String(s || "").normalize("NFKD").replace(/\b(and|the)\b|&/gi, " "));
  const now = new Map(RENAMED.trim().split("\n").map((x) => x.split(" > ")).map(([a, b]) => [name(a), b]));

  // 缩写：每个词都对得上才算（Phys. Rev. Lett. ↔ Physical Review Letters；Natl ↔ National）
  const STOP = /^(a|an|the|of|and|for|in|on|to|de|la|et|der|die|das|und|des|di|del)$/;
  const split = (s) => String(s || "").normalize("NFKD").replace(/[\u0300-\u036f]/g, "").replace(/\bu\.? ?s\.? ?a\b\.?/i, "united states america").toLowerCase().split(/[^a-z0-9]+/).filter((w) => w && !STOP.test(w));
  const short = (a, w) => {
    if (a === "phys") return /^physi[ck]/.test(w); // Phys. 是物理，不是 Physiol.（生理）、Physiother.（理疗）
    if (w.startsWith(a)) return true;
    if (a.length < 3 || a[0] !== w[0] || a[a.length - 1] !== w[w.length - 1]) return false;
    let i = 0;
    for (const c of w) if (c === a[i]) i++;
    return i === a.length;
  };
  /** 表里有哪几本期刊的名字能缩写成这样。 */
  function guess(t, title) {
    const q = split(title), out = new Set();
    if (q.length < 2 || q.join("").length < 5) return [];
    for (const x of t.name.values()) {
      const w = split(x.journal);
      if (w.length === q.length && w.every((y, i) => short(q[i], y))) out.add(x);
    }
    return [...out];
  }
  /** 对不上时，给几个名字像的：写的每个词按顺序都在那个刊名里。只供参考，不当成结果。 */
  function near(t, title) {
    const q = split(title), out = new Set();
    if (q.length < 2) return [];
    for (const x of t.name.values()) {
      let i = 0;
      const w = split(x.journal);
      for (const y of w) if (i < q.length && short(q[i], y)) i++;
      if (i === q.length && w.length <= q.length + 4) out.add(x.journal);
    }
    return [...out].sort((a, b) => a.length - b.length).slice(0, 5);
  }

  /** CSV 文字 → 一行一行的数组。引号里的逗号、换行、两个连着的引号都认。 */
  function rows(text) {
    const out = [];
    let row = [], cell = "", quoted = false;
    text = text.replace(/^\ufeff/, "");
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (quoted) {
        if (c !== '"') cell += c;
        else if (text[i + 1] === '"') { cell += c; i++; }
        else quoted = false;
      } else if (c === '"') quoted = true;
      else if (c === ",") { row.push(cell); cell = ""; }
      else if (c === "\n") { row.push(cell.replace(/\r$/, "")); out.push(row); row = []; cell = ""; }
      else cell += c;
    }
    if (cell || row.length) { row.push(cell); out.push(row); }
    return out;
  }

  /** 分区表 → { issn: Map, name: Map }，每一项是一本期刊。认不出表头返回 null。 */
  function index(text, year) {
    const all = rows(text), at = all.slice(0, 10).findIndex((r) => r.some((c) => /分区/.test(c)));
    if (at < 0) return null;
    const head = all[at].map((c) => c.trim()), col = (re) => head.findIndex((c) => re.test(c));
    const J = col(/^(journal( name| title)?|期刊(名称?|全称)?|刊名)$/i), I = head.map((c, i) => (/issn/i.test(c) ? i : -1)).filter((i) => i >= 0);
    const Z = col(/^(大类)?分区$/), A = col(/^大类(中文名|名称)?$/), T = col(/^top/i), Y = col(/^年份$/);
    if (Z < 0 || (J < 0 && !I.length)) return null;
    const subs = [1, 2, 3, 4, 5, 6].map((k) => [col(new RegExp(`^小类${k}$`)), col(new RegExp(`^小类${k}分区$`))]).filter(([a, b]) => a >= 0 && b >= 0);
    const t = { issn: new Map(), name: new Map() }, first = (m, k, v) => k && !m.has(k) && m.set(k, v);
    const num = (s) => Number((String(s || "").match(/^\s*([1-4])/) || [])[1] || 0);
    for (const r of all.slice(at + 1)) {
      const zone = num(r[Z]);
      if (!zone) continue;
      const issn = I.flatMap((i) => String(r[i] || "").split(/[/,;\s]+/)).map((s) => s.toUpperCase()).filter((s) => ISSN.test(s));
      const one = {
        journal: J >= 0 ? r[J].trim() : "", issn: [...new Set(issn)], zone, area: A >= 0 ? (r[A] || "").trim() : "", top: T >= 0 && /^(是|top|yes|1)$/i.test((r[T] || "").trim()), year: Number(r[Y]) || year || 0,
        subs: subs.map(([a, b]) => ({ name: (r[a] || "").trim(), zone: num(r[b]) })).filter((x) => x.name),
      };
      for (const i of one.issn) first(t.issn, i, one);
      if (flat(one.journal).length >= 4) for (const k of [flat(one.journal), name(one.journal)]) first(t.name, k, one);
    }
    return t;
  }

  /** 取一张表：几个网址挨个试，都不行就报错。 */
  function table(id, list, year, get) {
    if (!loaded.has(id)) {
      const job = (async () => {
        let why = "";
        for (const u of list) {
          try {
            const r = await get(u);
            const t = r.ok ? index(await r.text(), year) : null;
            if (t) return t;
            why = r.ok ? "表头认不出来" : `网站返回 ${r.status}`;
          } catch (e) {
            why = String((e && e.message) || e);
          }
        }
        throw new Error("分区表没有下载成功：" + why);
      })();
      loaded.set(id, job);
      job.catch(() => loaded.delete(id)); // 没成功的不记：下次再试
    }
    return loaded.get(id);
  }

  const wait = (ms) => new Promise((ok) => setTimeout(ok, ms));
  let line = Promise.resolve(), last = 0;
  /** 问 Crossref：排队，一次一个，中间至少隔一秒。它对没登记的来访者限得很紧，几个一起问就会被拒绝。 */
  function crossref(doi, get) {
    const job = line.then(async () => {
      await wait(Math.max(0, last + 1000 - Date.now()));
      last = Date.now();
      return get("https://api.crossref.org/works/" + encodeURIComponent(doi));
    });
    line = job.catch(() => 0);
    return job;
  }

  /** 用户给的是刊名、刊号还是论文的 DOI：换成 { title, issn }。 */
  async function journal(q, get) {
    const s = String(q || "").trim(), d = decodeURIComponent(s.replace(/%(?![0-9a-f]{2})/gi, "%25")).match(/10\.\d{4,9}\/[^\s"<>?#]+/);
    if (ISSN.test(s)) return { title: "", issn: [s.toUpperCase()] };
    if (/^\d{7}[\dX]$/i.test(s)) return { title: "", issn: [(s.slice(0, 4) + "-" + s.slice(4)).toUpperCase()] };
    if (!d) return { title: NICK[s.replace(/[\s.]/g, "").toUpperCase()] || s, issn: [] };
    const r = await crossref(d[0].replace(/[.,;)]+$/, ""), get);
    if (!r.ok) throw new Error(r.status === 404 ? "Crossref 里没有这个 DOI" : `Crossref 没有回应（${r.status}）`);
    const m = (await r.json()).message || {};
    return { title: (m["container-title"] || [])[0] || "", issn: (m.ISSN || []).map((x) => x.toUpperCase()), type: m.type };
  }

  const none = (query, text, more) => Object.assign({ query, found: false, zone: 0, area: "", top: false, year: 0, journal: "", issn: [], subs: [], folder: FOLDER[4], text, source: "", maybe: [] }, more);
  const words = (x, source) => Object.assign({ found: true }, x, { folder: FOLDER[x.zone], text: `中科院 ${x.zone} 区（${[x.area, x.year ? x.year + " 年版" : "", x.top ? "Top 期刊" : ""].filter(Boolean).join("，")}）${x.guess ? `，按缩写认的是 ${x.journal}，请核对` : ""}`, source });

  async function casZone(query, options) {
    const o = options || {}, get = o.fetch || ((u) => fetch(u));
    let j;
    try {
      j = await journal(query, get);
    } catch (e) {
      return none(query, e.message);
    }
    if (!j.title && !j.issn.length) return none(query, j.type === "posted-content" ? "这是预印本，还没有发表在期刊上" : "没查到是哪本期刊");
    const maybe = [], called = (t, s) => t.name.get(flat(s)) || (name(s).length >= 4 ? t.name.get(name(s)) : undefined);
    const find = (t) => {
      const x = j.issn.map((i) => t.issn.get(i)).find(Boolean) || called(t, j.title) || called(t, now.get(name(j.title)));
      if (x) return x;
      const L = guess(t, j.title);
      if (L.length === 1) return Object.assign({ guess: true }, L[0]);
      for (const y of L.length ? L.map((z) => z.journal) : near(t, j.title)) if (!maybe.includes(y)) maybe.push(y);
    };
    const own = o.table ? [].concat(o.table) : null, text = own && own.length === 1 && /\n/.test(own[0]) ? own[0] : "";
    let why = "";
    try {
      if (text) {
        if (!loaded.has(text)) loaded.set(text, index(text));
        const t = loaded.get(text), x = t && find(t);
        if (!t) return none(query, "你给的分区表认不出表头：要有刊名或 ISSN、大类、大类分区这几栏");
        if (x) return words(Object.assign({ query }, x), "你提供的分区表");
      } else {
        for (const y of own ? [0] : YEARS) {
          const x = find(await table(own ? own.join(" ") : y, own || urls(y), y, get));
          if (x) return words(Object.assign({ query }, x), own ? "你提供的分区表" : "第三方整理的公开表 ShowJCR" + (y === YEARS[0] ? "" : `（${YEARS[0]} 年版里没有，用的是 ${y} 年版）`));
        }
      }
    } catch (e) {
      why = e.message;
    }
    if (o.key && j.title) {
      try {
        const r = await get(`https://www.easyscholar.cc/open/getPublicationRank?secretKey=${encodeURIComponent(o.key)}&publicationName=${encodeURIComponent(j.title)}`);
        const all = ((((await r.json()) || {}).data || {}).officialRank || {}).all || {}, m = String(all.sciUp || all.sciBase || "").match(/^\s*(.*?)\s*([1-4])\s*区/);
        if (m) return words({ query, journal: j.title, issn: j.issn, zone: Number(m[2]), area: m[1], top: /TOP/i.test(all.sciUpTop || ""), year: 0, subs: [] }, "easyScholar（你自己的密钥）");
      } catch (e) {
        why = why || "easyScholar 没有回应";
      }
    }
    return none(query, why || (maybe.length ? "没有查到，名字像的有：" + maybe.slice(0, 5).join("；") + "。请写全名或者 ISSN" : "中科院分区表里没有这本期刊"), { journal: j.title, issn: j.issn, maybe });
  }

  /** 一次查很多个：分区表只下载一次；论文的 DOI 自动排队去查。 */
  const casZones = (list, options) => Promise.all(Array.from(list, (q) => casZone(q, options)));

  async function main(argv) {
    const q = argv.filter((x) => !x.startsWith("--"));
    if (!q.length) return console.log('用法：node cas.js "刊名" 或 ISSN 或 论文的 DOI（可以写好几个；加 --json 输出原始结果）');
    const L = await casZones(q, { key: process.env.EASYSCHOLAR_KEY });
    console.log(argv.includes("--json") ? JSON.stringify(L, null, 1) : L.map((x) => `${x.query}\t${x.text}${x.found ? `\t${x.journal}\t${x.source}` : ""}`).join("\n"));
  }

  return { casZone, casZones, main };
});
