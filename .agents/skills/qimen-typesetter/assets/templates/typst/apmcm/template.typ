// QIMEN Clean-Room Typst Template: APMCM (Asia and Pacific Mathematical Contest in Modeling)
// English contest layout aligned with QIMEN apmcm.tex (2026 official APMCM spec):
// - A4 paper, 1in margins, Times New Roman 12pt body.
// - Page 1: Dedicated APMCM Summary Sheet (Problem Chosen / Year APMCM / Team Control Number,
//   Title, Summary, Keywords) with no running header/footer.
// - Page 2: Directory / Table of Contents (outline) before the main body.
// - Page 3+: Main Body (<= 25 pages; Appendices unlimited) with running header
//   (Team Control Number and Page X of Y).
// - Provides qimen-table(...) three-line table helper and framed qimen-memo(...) Policy
//   Memorandum box matching QIMEN's LaTeX apmcmmemo environment.
// - Strictly anonymous PDF metadata (no student, advisor, or institution names).

#let _en-body-font = ("Times New Roman", "Liberation Serif", "Nimbus Roman")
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
          ..headers.map(h => text(font: _en-body-font, size: 10.5pt, weight: "bold")[#h]),
          table.hline(stroke: 0.6pt),
        ),
      )
    } else {
      (table.hline(stroke: 1.2pt),)
    },
    ..rows.flatten().map(cell => text(font: _en-body-font, size: 10.5pt)[#cell]),
    table.hline(stroke: 1.2pt),
  )
  figure(
    tbl,
    caption: caption,
    kind: table,
    supplement: [Table],
  )
}

#let qimen-memo(
  to: "Decision Maker / Operations Director",
  from: "Team #APMCM0000",
  date: "2026",
  subject: "Actionable Policy and Operational Recommendations",
  body,
) = {
  let border-color = rgb("#2C3E50")
  let shade-color = rgb("#F4F6F9")
  v(0.5em)
  block(
    width: 100%,
    fill: shade-color,
    stroke: 0.8pt + border-color,
    inset: 8pt,
    breakable: false,
  )[
    #text(size: 13pt, weight: "bold")[MEMORANDUM]
    #v(0.2em)
    #line(length: 100%, stroke: 0.6pt + border-color)
    #v(0.3em)
    #grid(
      columns: (auto, 1fr),
      column-gutter: 0.9em,
      row-gutter: 0.35em,
      text(size: 11pt, weight: "bold")[TO:], text(size: 11pt)[#to],
      text(size: 11pt, weight: "bold")[FROM:], text(size: 11pt)[#from],
      text(size: 11pt, weight: "bold")[DATE:], text(size: 11pt)[#date],
      text(size: 11pt, weight: "bold")[SUBJECT:], text(size: 11pt)[#subject],
    )
  ]
  v(0.4em)
  body
  v(0.4em)
  line(length: 100%, stroke: 0.8pt + border-color)
  v(0.5em)
}

#let qimen-paper(
  title: "",
  abstract: none,
  keywords: (),
  team-number: "APMCM0000",
  problem-code: "A",
  contest-year: "2026",
  body,
) = {
  set document(title: "", author: ())

  set page(
    paper: "a4",
    margin: 1in,
    header: context {
      if counter(page).get().first() > 1 {
        set text(font: _en-body-font, size: 10pt)
        grid(
          columns: (1fr, 1fr),
          align: (left, right),
          [Team \##team-number],
          [Page #counter(page).display("1") of #counter(page).final().first()],
        )
        v(-0.45em)
        line(length: 100%, stroke: 0.4pt + black)
      }
    },
    footer: none,
    numbering: "1",
  )

  set text(
    font: _en-body-font,
    size: 12pt,
    lang: "en",
    region: "us",
  )
  set par(
    first-line-indent: 0pt,
    leading: 0.72em,
    spacing: 0.85em,
    justify: true,
  )

  set heading(numbering: "1.1.1")
  show heading: set block(sticky: true)
  show heading.where(level: 1): it => {
    set align(left)
    set text(font: _en-body-font, size: 14pt, weight: "bold")
    block(above: 14pt, below: 6pt, sticky: true, it)
  }
  show heading.where(level: 2): it => {
    set align(left)
    set text(font: _en-body-font, size: 12pt, weight: "bold")
    block(above: 10pt, below: 4pt, sticky: true, it)
  }
  show heading.where(level: 3): it => {
    set align(left)
    set text(font: _en-body-font, size: 12pt, weight: "bold", style: "italic")
    block(above: 8pt, below: 3pt, sticky: true, it)
  }

  set figure(gap: 0.65em)
  show figure.where(kind: image): set figure(supplement: [Figure])
  show figure.where(kind: table): set figure.caption(position: top)
  show figure.caption: it => {
    set text(font: _en-body-font, size: 10.5pt)
    align(center, it)
  }

  set math.equation(numbering: "(1)", supplement: [Equation])

  show raw.where(block: true): it => {
    set text(font: _mono-font, size: 9pt)
    block(
      width: 100%,
      fill: rgb("#F6F7F9"),
      stroke: 0.5pt + rgb("#CCCCCC"),
      inset: 8pt,
      radius: 2pt,
      breakable: true,
      it,
    )
  }
  show raw.where(block: false): it => text(font: _mono-font, size: 10.5pt, it)

  // Page 1: Dedicated APMCM Summary Sheet
  line(length: 100%, stroke: 1.2pt + black)
  v(0.25em)
  grid(
    columns: (1fr, 1.4fr, 1fr),
    align: (left, center, right),
    row-gutter: 0.35em,
    text(weight: "bold")[Problem Chosen],
    text(weight: "bold")[#contest-year APMCM],
    text(weight: "bold")[Team Control Number],
    text(size: 16pt, weight: "bold")[#problem-code],
    text(weight: "bold")[Summary Sheet],
    text(size: 16pt, weight: "bold")[#team-number],
  )
  v(0.25em)
  line(length: 100%, stroke: 1.2pt + black)

  v(0.75em)
  align(center, text(size: 15pt, weight: "bold")[#title])
  v(0.45em)
  align(center, text(size: 13pt, weight: "bold")[Summary])
  v(0.25em)

  if abstract != none and abstract != "" {
    abstract
  }

  let kw-text = if type(keywords) == array {
    keywords.join("; ")
  } else {
    keywords
  }
  if kw-text != none and kw-text != "" {
    v(0.7em)
    par(first-line-indent: 0pt)[
      #text(weight: "bold")[Keywords:] #kw-text
    ]
  }

  // Page 2: Directory / Table of Contents
  pagebreak(weak: true)
  outline(title: [Contents], indent: 1.5em)

  // Page 3+: Main Body (<= 25 pages; Appendices unlimited)
  pagebreak(weak: true)
  body
}
