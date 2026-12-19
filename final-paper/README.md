# LLM bug detection course report

Open paper.tex as the main document in Overleaf, or run `latexmk -pdf paper.tex`. For a manual build, run pdflatex paper.tex, bibtex paper, then pdflatex paper.tex twice. All four figure PDFs are included. The compiled report is preview.pdf.

## Figure sources

Run `python make_figures.py` with the Inter font, Matplotlib and NumPy installed to redraw Figure 4. Figure 1 comes from `analysis/make_design.py`, and Figures 2 and 3 from `analysis/make_figs.py`. Both read the committed score tables through the experiment folder, for example `python3 -I analysis/make_figs.py ../llm-gauze-experiments <scratch dir>`, and check every plotted count against analyze-output.txt. Copy fig_design.pdf, fig_size_tokens.pdf and fig_per_bug.pdf from the scratch directory, since make_design.py also draws an older version of Figure 4.

Table 4 uses the same per-bug results that Figure 3 shows. Table 6 summarizes the exploratory comparison reported in the text.

The analysis directory holds the scripts for Figures 1 to 3 and fp_cluster.py, which gives the per-bug false-positive tests. They read the llm-gauze-experiments folder of this repository and are not needed to compile the report.
