"""PowerPoint-Dateien für den Import in ProPresenter vorbereiten (korrigierte .pptx, keine .pro).

    from songbridge.pptx_prep import prepare, Options
    report = prepare("Willkommensfolien.pptx")          # -> Willkommensfolien_propresenter.pptx
    print(report.text())
"""

from .process import Options, Report, output_path, prepare

__all__ = ["prepare", "Options", "Report", "output_path"]
