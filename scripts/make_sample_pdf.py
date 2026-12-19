"""Writes sample_docs/company_policy.pdf (a tiny hand-made PDF) so you can test RAG immediately."""
import os

lines = [
    "ACME Corp Employee Handbook (Excerpt)", "",
    "LEAVE POLICY",
    "- Full-time employees get 20 days of paid annual leave per year.",
    "- Up to 5 unused days may be carried forward to the next year.",
    "- Leave of more than 5 consecutive days needs manager approval.", "",
    "PURCHASE POLICY",
    "- Purchases under $1,000 can be approved by the team lead.",
    "- Purchases from $1,000 to $5,000 need department head approval.",
    "- Purchases above $5,000 need finance director approval and 3 vendor quotes.", "",
    "EXPENSE POLICY",
    "- Meal allowance while travelling is $50 per day.",
    "- Expense claims must be submitted within 30 days with receipts.", "",
    "REMOTE WORK POLICY",
    "- Employees may work remotely up to 3 days per week.",
    "- Working remotely from another country requires HR approval.",
]
esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
content = "BT /F1 11 Tf 50 780 Td 16 TL\n" + "\n".join(f"({esc(l)}) Tj T*" for l in lines) + "\nET"
objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
out, offsets = "%PDF-1.4\n", []
for i, o in enumerate(objs, 1):
    offsets.append(len(out))
    out += f"{i} 0 obj\n{o}\nendobj\n"
xref = len(out)
out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n" + "".join(f"{o:010d} 00000 n \n" for o in offsets)
out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF"
os.makedirs("sample_docs", exist_ok=True)
open("sample_docs/company_policy.pdf", "wb").write(out.encode("latin-1"))
print("Created sample_docs/company_policy.pdf")
