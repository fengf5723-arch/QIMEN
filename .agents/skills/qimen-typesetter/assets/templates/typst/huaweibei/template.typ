// QIMEN Clean-Room Typst Template: HuaweiBei / GMCM (中国研究生数学建模竞赛)
// Clean graduate mathematical modeling layout:
// - A4 paper, 2.5cm margins, Times New Roman + SimSun 12pt body, SimHei headings.
// - Page 1: Anonymous contest header strip (year / problem code / team number),
//   paper title, abstract, and keywords.
// - Strictly anonymous PDF metadata (no personal or institutional identifiers).

#let _zh-body-font = ("Times New Roman", "SimSun", "Songti SC", "Noto Serif CJK SC")
#let _zh-head-font = ("Times New Roman", "SimHei", "Microsoft YaHei", "Heiti SC", "Noto Sans CJK SC")
#let _zh-bold-font = ("Times New Roman", "SimHei", "Microsoft YaHei", "Heiti SC", "Noto Sans CJK SC")
#let _mono-font = ("Consolas", "DejaVu Sans Mono", "Courier New")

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
  team-number: "GMCM0000",
  problem-code: "A",
  contest-year: "2026",
  body,
) = {
  set document(title: "", author: ())

  set page(
    paper: "a4",
    margin: (top: 2.5cm, bottom: 2.5cm, left: 2.5cm, right: 2.5cm),
    header: context {
      if counter(page).get().first() > 1 {
        set text(font: _zh-body-font, size: 9.5pt, fill: rgb("#444444"))
        grid(
          columns: (1fr, 1fr),
          align: (left, right),
          [#contest-year 年中国研究生数学建模竞赛],
          [选题：#problem-code　队号：#team-number],
        )
        v(-0.45em)
        line(length: 100%, stroke: 0.4pt + rgb("#888888"))
      }
    },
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
    leading: 0.92em,
    spacing: 0.92em,
    justify: true,
  )

  set heading(numbering: "1.1.1")
  show heading: set block(sticky: true)
  show heading.where(level: 1): it => {
    set align(center)
    set text(font: _zh-head-font, size: 14pt, weight: "bold")
    block(above: 14pt, below: 8pt, sticky: true, it)
  }
  show heading.where(level: 2): it => {
    set align(left)
    set text(font: _zh-head-font, size: 12.5pt, weight: "bold")
    block(above: 10pt, below: 5pt, sticky: true, it)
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
      fill: rgb("#F8F9FA"),
      stroke: 0.5pt + rgb("#CCCCCC"),
      inset: 8pt,
      radius: 2pt,
      breakable: true,
      it,
    )
  }
  show raw.where(block: false): it => text(font: _mono-font, size: 10.5pt, it)

  // Page 1: Graduate contest summary cover header + Title + Abstract + Keywords
  align(right)[
    #table(
      columns: (auto, auto),
      align: center,
      stroke: 0.6pt + rgb("#444444"),
      inset: (x: 10pt, y: 4pt),
      text(font: _zh-head-font, size: 10.5pt)[选题], text(font: "Times New Roman", size: 10.5pt, weight: "bold")[#problem-code],
      text(font: _zh-head-font, size: 10.5pt)[参赛队号], text(font: "Times New Roman", size: 10.5pt, weight: "bold")[#team-number],
    )
  ]
  v(0.5cm)
  align(center, text(font: _zh-head-font, size: 16pt, weight: "bold")[#title])
  v(0.45cm)
  align(center, text(font: _zh-head-font, size: 14pt, weight: "bold")[摘　要])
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
