% qimen-cumcm.cls -- QIMEN 国赛（CUMCM）论文文档类
% Copyright (c) 2026 fengf5723-arch. MIT License, see LICENSE.
% 本文件依据全国大学生数学建模竞赛公开的论文格式规范独立编写，
% 未复制任何第三方模板代码。编译：xelatex。
\NeedsTeXFormat{LaTeX2e}
\ProvidesClass{qimen-cumcm}[2026/10/16 v1.0 QIMEN CUMCM paper class]

% 选项：commitment 打开时输出承诺书页与编号专用页（默认关闭，按当年官方要求决定是否附加）
\newif\ifqm@commit \qm@commitfalse
\DeclareOption{commitment}{\qm@committrue}
\DeclareOption*{\PassOptionsToClass{\CurrentOption}{ctexart}}
\ProcessOptions\relax
\LoadClass[a4paper,zihao=-4,linespread=1.3]{ctexart}

\RequirePackage[top=2.5cm,bottom=2.5cm,left=2.5cm,right=2.5cm]{geometry}
\RequirePackage{amsmath,amssymb,amsthm,bm}
\RequirePackage{graphicx,float,booktabs,longtable,multirow,array}
\RequirePackage[font=small,labelsep=space]{caption}
\RequirePackage{enumitem}
\RequirePackage{listings,xcolor}
\RequirePackage{fancyhdr}
\RequirePackage[hidelinks]{hyperref}

% 西文字体：有 Times New Roman 就用，没有保持默认
\IfFontExistsTF{Times New Roman}{\setmainfont{Times New Roman}}{}

% ---------- 字体层级（命令名供 qimen-typesetter 检查脚本识别） ----------
\newcommand{\titlefont}{\zihao{3}\heiti\centering}
\newcommand{\sectiontitlefont}{\zihao{4}\heiti}
\newcommand{\keywordfont}{\heiti}
\newcommand{\appendixtitlefont}{\zihao{4}\heiti}
\newcommand{\bodyfont}{\zihao{-4}\songti}
\newcommand{\paperstrong}[1]{{\heiti #1}}

% ---------- 标题样式：一、 / 1.1 / 1.1.1 ----------
\ctexset{
  section={name={,、},number=\chinese{section},format=\zihao{4}\heiti\centering,
           aftername={},beforeskip=1.2ex,afterskip=1ex},
  subsection={format=\zihao{-4}\heiti,number=\arabic{section}.\arabic{subsection},
           beforeskip=0.8ex,afterskip=0.5ex},
  subsubsection={format=\zihao{-4}\heiti,
           number=\arabic{section}.\arabic{subsection}.\arabic{subsubsection},
           beforeskip=0.6ex,afterskip=0.4ex},
}
\numberwithin{equation}{section}
\renewcommand{\thetable}{\arabic{table}}
\renewcommand{\thefigure}{\arabic{figure}}
\newtheorem{theorem}{定理}[section]
\newtheorem{lemma}[theorem]{引理}
\theoremstyle{definition}
\newtheorem{definition}[theorem]{定义}
\renewcommand{\proofname}{证明}
\setlist{nosep,leftmargin=2em}
% pandoc 转出的 LaTeX 会用到 \tightlist
\providecommand{\tightlist}{\setlength{\itemsep}{0pt}\setlength{\parskip}{0pt}}
\@ifundefined{c@none}{\newcounter{none}}{}

% ---------- 页眉页脚：只有页码，不出现任何身份信息 ----------
\pagestyle{fancy}\fancyhf{}\fancyfoot[C]{\thepage}
\renewcommand{\headrulewidth}{0pt}

% ---------- 代码附录 ----------
\lstset{basicstyle=\ttfamily\small,breaklines=true,columns=fullflexible,
  frame=single,numbers=left,numberstyle=\tiny,showstringspaces=false}

% ---------- 元信息 ----------
\newcommand{\qm@title}{}\newcommand{\qm@keywords}{}
\renewcommand{\title}[1]{\renewcommand{\qm@title}{#1}}
\newcommand{\keywords}[1]{\renewcommand{\qm@keywords}{#1}}
\newcommand{\qm@problem}{\underline{\hspace{2em}}}
\newcommand{\problem}[1]{\renewcommand{\qm@problem}{#1}}

% ---------- 承诺书页与编号专用页（内容为占位，按当年官方文件填写） ----------
\newcommand{\qm@line}[1]{\makebox[#1]{\hrulefill}}
\newcommand{\commitmentpages}{%
  \thispagestyle{empty}
  \begin{center}{\zihao{3}\heiti 全国大学生数学建模竞赛\\[0.5ex] 承\quad 诺\quad 书}\end{center}
  \vspace{1em}
  我们仔细阅读了竞赛规则，并以本页确认遵守规则（具体条款以当年官方承诺书为准，此处请粘贴官方原文）。

  \vspace{2em}
  \begin{tabular}{@{}ll@{}}
  所选题号：& \qm@problem \\[1ex]
  参赛编号：& \qm@line{6cm} \\[1ex]
  参赛学校：& \qm@line{6cm} \\[1ex]
  队员签名：& 1.\,\qm@line{2.5cm}\quad 2.\,\qm@line{2.5cm}\quad 3.\,\qm@line{2.5cm} \\[1ex]
  指导教师：& \qm@line{6cm} \\[1ex]
  日\qquad 期：& \qm@line{3cm}\ 年\ \qm@line{1cm}\ 月\ \qm@line{1cm}\ 日
  \end{tabular}
  \clearpage
  \thispagestyle{empty}
  \begin{center}{\zihao{3}\heiti 编号专用页}\end{center}
  \vspace{1em}
  \begin{center}
  \begin{tabular}{|p{4cm}|p{4cm}|}\hline
  赛区评阅编号 & 全国评阅编号\\ \hline
  & \\[3ex]\hline
  \end{tabular}
  \end{center}
  \clearpage}

% ---------- 标题 + 摘要页 ----------
\newenvironment{abstractpage}{%
  \ifqm@commit\commitmentpages\fi
  \setcounter{page}{1}
  {\titlefont \qm@title\par}\vspace{1ex}
  {\centering\sectiontitlefont 摘\quad 要\par}\vspace{0.5ex}
}{%
  \par\vspace{1ex}\noindent{\keywordfont 关键词：}\qm@keywords
  \clearpage}

% ---------- 参考文献与附录 ----------
\renewcommand{\refname}{参考文献}
\newcommand{\qmappendix}{\clearpage
  \section*{\appendixtitlefont 附录}\addcontentsline{toc}{section}{附录}
  \setcounter{subsection}{0}\ctexset{subsection/number=附录\arabic{subsection}}}
\endinput
