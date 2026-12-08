// QIMEN Clean-Room Typst Template: CUMCM (全国大学生数学建模竞赛)
// Compliant with 2026 CUMCM electronic submission layout:
// - A4 paper, 2.5cm margins, centered Arabic page numbers starting at 1 on Page 1.
// - NO table of contents generated.
// - Page 1 contains title, abstract, and keywords; main body starts on Page 2.
// - Strictly anonymous: no author, school, region, or advisor fields.

#let _zh-body-font = ("Times New Roman", "SimSun", "Songti SC", "Noto Serif CJK SC")
#let _zh-head-font = ("Times New Roman", "SimHei", "Microsoft YaHei", "Heiti SC", "Noto Sans CJK SC")
#let _zh-bold-font = ("Times New Roman", "SimHei", "Microsoft YaHei", "Heiti SC", "Noto Sans CJK SC")
#let _mono-font = ("Consolas", "DejaVu Sans Mono", "Courier New")

#let _cn-heading-num(n) = {
  let digits = ("零", "一", "二", "三", "四", "五", "六", "七", "八", "九")
  if n <= 0 {
    str(n)
  } else if n < 10 {
    digits.at(n)
  } else if n == 10 {
    "十"
  } else if n < 20 {
    "十" + digits.at(n - 10)
  } else if n < 100 {
    let tens = calc.quo(n, 10)
    let ones = calc.rem(n, 10)
    digits.at(tens) + "十" + if ones == 0 { "" } else { digits.at(ones) }
  } else {
    str(n)
  }
}

#let qimen-table(
  caption: none,
  headers: (),
  rows: (),
  align: auto,
) = {
  let col-count = if headers.len() > 0 {
    headers.len()
  } else if rows.len() > 0 {
    rows.first().len()
  } else {
    1
  }
  let col-align = if align == auto {
    (left,) + range(calc.max(0, col-count - 1)).map(_ => center)
  } else {
    align
  }
  let tbl = table(
    columns: col-count,
    align: col-align,
    stroke: none,
    inset: (x: 6pt, y: 4.5pt),
    ..if headers.len() > 0 {
      (
        table.header(
          table.hline(stroke: 1.2pt),
          ..headers.map(h => text(font: _zh-bold-font, size: 10.5pt, weight: "bold")[#h]),
          table.hline(stroke: 0.6pt),
        ),
      )
    } else {
      (table.hline(stroke: 1.2pt),)
    },
    ..rows.flatten().map(cell => text(font: _zh-body-font, size: 10.5pt)[#cell]),
    table.hline(stroke: 1.2pt),
  )
  figure(
    tbl,
    caption: caption,
    kind: table,
    supplement: [表],
  )
}

#let qimen-paper(
  title: "",
  abstract: none,
  keywords: (),
  team-number: "T0000",
  problem-code: "A",
  contest-year: "2026",
  body,
) = {
  // Keep PDF metadata anonymous; team-number / problem-code / contest-year are accepted
  // for uniform entrypoint compatibility and intentionally omitted from CUMCM pages.
  let _ = (team-number, problem-code, contest-year)
  set document(title: "", author: ())

  set page(
    paper: "a4",
    margin: (top: 2.5cm, bottom: 2.5cm, left: 2.5cm, right: 2.5cm),
    header: none,
    footer: align(center, text(font: "Times New Roman", size: 10.5pt, context counter(page).display("1"))),
    numbering: "1",
  )

  set text(
    font: _zh-body-font,
    size: 12pt,
    lang: "zh",
    region: "cn",
  )
  show strong: set text(font: _zh-bold-font, weight: "bold")
  set par(
    first-line-indent: 2em,
    leading: 0.9em,
    spacing: 0.9em,
    justify: true,
  )

  set heading(numbering: (..nums) => {
    let arr = nums.pos()
    if arr.len() == 1 {
      _cn-heading-num(arr.at(0)) + "、"
    } else {
      arr.map(str).join(".")
    }
  })
  show heading: set block(sticky: true)
  show heading.where(level: 1): it => {
    set align(center)
    set text(font: _zh-head-font, size: 14pt, weight: "regular")
    block(above: 12pt, below: 7pt, sticky: true, it)
  }
  show heading.where(level: 2): it => {
    set align(left)
    set text(font: _zh-head-font, size: 12pt, weight: "regular")
    block(above: 8pt, below: 4pt, sticky: true, it)
  }
  show heading.where(level: 3): it => {
    set align(left)
    set text(font: _zh-head-font, size: 12pt, weight: "regular")
    block(above: 8pt, below: 4pt, sticky: true, it)
  }

  set figure(gap: 0.65em)
  show figure.where(kind: image): set figure(supplement: [图])
  show figure.where(kind: table): set figure.caption(position: top)
  show figure.caption: it => {
    set text(font: _zh-body-font, size: 11pt)
    align(center, it)
  }

  set math.equation(numbering: "(1)", supplement: [式])

  show raw.where(block: true): it => {
    set text(font: _mono-font, size: 9.5pt)
    block(
      width: 100%,
      fill: rgb("#FAFAFA"),
      stroke: 0.5pt + rgb("#CCCCCC"),
      inset: 8pt,
      radius: 2pt,
      breakable: true,
      it,
    )
  }
  show raw.where(block: false): it => text(font: _mono-font, size: 10.5pt, it)

  // Page 1: Title, Abstract, and Keywords (no TOC page)
  v(0.6cm)
  align(center, text(font: _zh-head-font, size: 16pt)[#title])
  v(0.45cm)
  align(center, text(font: _zh-head-font, size: 14pt)[摘　要])
  v(0.3cm)

  if abstract != none and abstract != "" {
    abstract
  }

  let kw-text = if type(keywords) == array {
    keywords.join("；")
  } else {
    keywords
  }
  if kw-text != none and kw-text != "" {
    v(0.45cm)
    par(first-line-indent: 0pt)[
      #text(font: _zh-head-font, size: 12pt, weight: "bold")[关键词：] #kw-text
    ]
  }

  pagebreak(weak: true)
  body
}
