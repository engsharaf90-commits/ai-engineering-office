# Reports

Generated reports (executive briefing, end-of-day, project progress, company profile, proposals, BOQs) are stored as
versioned **Documents** (database + `storage/`) and downloaded from the dashboard (Reports, Documents).
Templates are in `../templates/*.yaml`; the generator is `backend/app/reports/generator.py` (DOCX, XLSX, PPTX, PDF,
Arabic right-to-left supported).
