# LLM bug detection course report

Open paper.tex as the main document in Overleaf, or run `latexmk -pdf paper.tex`. For a manual build, run pdflatex paper.tex, bibtex paper, then pdflatex paper.tex twice. All four figure PDFs are included. The compiled report is preview.pdf.

## Figure sources

Run `python make_figures.py` with the Inter font, Matplotlib and NumPy installed to redraw Figures 2 and 4. Figures 1 and 3 are the unchanged vector PDFs from the original report.

The original experiment logs were unavailable. Figure 2 uses plot_data.json, reconstructed from the supplied vector plot. Token positions and fitted curves are approximate. The curves and shaded bands reproduce the published plot geometry without refitting the models. Review totals were checked against the paper. Table 4 uses counts from Figure 3. Table 6 summarizes the exploratory comparison reported in the text.

The analysis directory preserves the original scripts for reference. They depend on the separate experiment repository and generate the earlier figure layouts. They are not needed to compile the report.
