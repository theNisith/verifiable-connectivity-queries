#!/usr/bin/env bash
# Build the paper: numbers and tables from data/, then PDF. Run from this folder.
set -euo pipefail
cd "$(dirname "$0")"
PY="${PY:-python}"
"$PY" gen_numbers.py
mkdir -p figures
cat > figures/catalog.tex <<'TEX'
\documentclass[border=2pt]{standalone}
\usepackage{mathptmx}
\usepackage{pgfplots}
\pgfplotsset{compat=1.17}
\begin{document}
\input{../fig_catalog.tex}
\end{document}
TEX
(cd figures && pdflatex -interaction=nonstopmode -halt-on-error catalog.tex > catalog.build.log 2>&1) || { echo "figure failed"; tail -20 figures/catalog.build.log; exit 1; }
sed 's/fig_catalog/fig_switch/' figures/catalog.tex > figures/switch.tex
(cd figures && pdflatex -interaction=nonstopmode -halt-on-error switch.tex > switch.build.log 2>&1) || { echo "figure failed"; tail -20 figures/switch.build.log; exit 1; }
sed 's/fig_catalog/fig_claim/' figures/catalog.tex > figures/claim.tex
(cd figures && pdflatex -interaction=nonstopmode -halt-on-error claim.tex > claim.build.log 2>&1) || { echo "figure failed"; tail -20 figures/claim.build.log; exit 1; }
sed 's/fig_catalog/fig_parties/' figures/catalog.tex > figures/parties.tex
(cd figures && pdflatex -interaction=nonstopmode -halt-on-error parties.tex > parties.build.log 2>&1) || { echo "figure failed"; tail -20 figures/parties.build.log; exit 1; }
[ -f main.tex ] || { echo "numbers, tables and figures written; the manuscript source is not part of this package"; exit 0; }
pdflatex -interaction=nonstopmode main.tex > /dev/null 2>&1 || true
bibtex main > /dev/null || true
pdflatex -interaction=nonstopmode main.tex > /dev/null 2>&1 || true
pdflatex -interaction=nonstopmode -halt-on-error main.tex > build.log 2>&1
grep -E "(Reference|Citation).*undefined" main.log && echo "WARNING: undefined references" || echo "no undefined references"
echo "built main.pdf (public preview without private author details; the submission PDF comes from package.sh)"
