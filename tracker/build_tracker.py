"""Builds <short_name>_Applications.xlsx in DATA_DIR from applications.json (the source of truth).
Run directly, or call build() (the server does this after saves). Needs openpyxl (optional): without it
build() raises ImportError, which the server treats as "no xlsx export"."""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
import config  # noqa: E402

DATA = os.path.join(config.DATA_DIR, "applications.json")
os.makedirs(os.path.join(config.DATA_DIR, "exports"), exist_ok=True)
XLSX = os.path.join(config.DATA_DIR, "exports", config.get_app().get("short_name", "HQ").replace(" ", "_") + "_Applications.xlsx")

headers=["Discussed","Company","Role","Track","Location","Comp (posted)","Variant","Fit","Match",
         "Key gaps to expect","Status","Applied","Follow up","Response","URL","Notes"]
KEYS=["discussed","company","role","track","location","comp","variant","fit","match",
      "gaps","status","applied_date","follow_up","response","url","notes"]

def track_of(a):
    """IC or Mgmt. Mirrors trackOf() in app/index.html: a.track overrides, else Manager-and-up titles are Mgmt."""
    if a.get("track") == "IC": return "IC"
    if a.get("track") == "Management": return "Mgmt"
    t = " " + re.sub(r"[^a-z0-9]+", " ", str(a.get("role") or "").lower()) + " "
    if re.search(r" (chief|cto|cio|cdo|ciso|cpo|caio|svp|evp|vp|avp|vice president|head of|director|president) ", t): return "Mgmt"
    if re.search(r" manager ", t) and not re.search(r" (product|program|project|account|solutions?|partner|customer success) manager ", t): return "Mgmt"
    return "IC"

def build(apps=None, out=XLSX):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
    from openpyxl.utils import get_column_letter
    if apps is None:
        apps = json.load(open(DATA, encoding="utf-8"))["applications"]
    wb = Workbook(); ws = wb.active; ws.title = "Applications"
    NAVY="1F3A5F"; HDR=PatternFill("solid",fgColor=NAVY); ALT=PatternFill("solid",fgColor="F2F5F9")
    AMBER=PatternFill("solid",fgColor="FDF4E0"); RED=PatternFill("solid",fgColor="FBE9E9")
    GREEN=PatternFill("solid",fgColor="E8F4EA")
    thin=Side(style="thin",color="D7DBE1"); BORDER=Border(left=thin,right=thin,top=thin,bottom=thin)
    R=[[track_of(a) if k=="track" else a.get(k,"") for k in KEYS] for a in apps]
    ws.append(headers)
    for r in R: ws.append(r)

    for c in range(1,len(headers)+1):
        cell=ws.cell(row=1,column=c)
        cell.font=Font(name="Arial",bold=True,color="FFFFFF",size=10); cell.fill=HDR
        cell.alignment=Alignment(vertical="center",wrap_text=True); cell.border=BORDER
    ws.row_dimensions[1].height=30

    for r in range(2,len(R)+2):
        status=ws.cell(row=r,column=11).value; fit=ws.cell(row=r,column=8).value
        for c in range(1,len(headers)+1):
            cell=ws.cell(row=r,column=c)
            cell.font=Font(name="Arial",size=10)
            cell.alignment=Alignment(vertical="top",wrap_text=True); cell.border=BORDER
            if r%2==0: cell.fill=ALT
        if status in ("REJECTED","Rejected"):
            for c in range(1,len(headers)+1): ws.cell(row=r,column=c).fill=RED
        elif status in ("Not applied","Advised skip","Skipped","Posting closed"):
            for c in range(1,len(headers)+1): ws.cell(row=r,column=c).fill=AMBER
        elif fit=="STRONG":
            for c in range(1,len(headers)+1): ws.cell(row=r,column=c).fill=GREEN
        ws.cell(row=r,column=8).font=Font(name="Arial",size=10,bold=(fit in("STRONG","SKIP","BLOCKED")))
        ws.row_dimensions[r].height=58

    widths=[11,22,38,8,22,20,17,10,8,42,14,11,11,14,30,46]
    for i,w in enumerate(widths,start=1): ws.column_dimensions[get_column_letter(i)].width=w
    ws.freeze_panes="A2"; ws.auto_filter.ref=f"A1:{get_column_letter(len(headers))}{len(R)+1}"

    lr=len(R)+3
    ws.cell(row=lr,column=1,value="LEGEND & NOTES").font=Font(name="Arial",bold=True,size=10,color=NAVY)
    notes=[
     "Generated from applications.json. Edit in the tracker app, not here.",
     "Amber rows = not applied, skipped or closed. Red rows = rejection received. Green rows = strongest fits.",
     "'Key gaps to expect' is your interview prep list. Do not claim these; prepare honest answers.",
     "Discussed date is when the posting was reviewed, which may differ from the actual submit date.",
    ]
    for i,n in enumerate(notes):
        ws.cell(row=lr+1+i,column=1,value=n).font=Font(name="Arial",size=9,color="5B626D")

    wb.save(out)
    return len(R)


if __name__ == "__main__":
    print("rows:", build())
