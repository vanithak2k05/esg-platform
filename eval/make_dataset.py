"""Generates the SYNTHETIC evaluation corpus (documents + questionnaires + ground truth).

All documents describe a fictional company (Veridian Textiles Limited). The numbers below are the
ground truth: documents are rendered FROM them, questionnaires are labelled AGAINST them.
Replace/extend with real public reports (BRSR / GRI) by adding files + labels in the same JSON format.

Run:  python eval/make_dataset.py
"""
import csv
import json
import random
from pathlib import Path

import openpyxl
from openpyxl.styles import Font
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
import docx

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "sample_data"
GT = ROOT / "eval" / "ground_truth"
OUT.mkdir(exist_ok=True)
GT.mkdir(parents=True, exist_ok=True)
CO = "Veridian Textiles Limited"
FY, PFY = "FY2023-24", "FY2022-23"

F_PDF = "Veridian_Sustainability_Report_FY2023-24.pdf"
F_XLS = "Veridian_Energy_Water_Workbook_FY2023-24.xlsx"
F_DOC = "Veridian_HR_Governance_FY2023-24.docx"
F_SCAN = "Veridian_Pune_Fuel_Record_SCANNED.pdf"
F_PR = "Veridian_Press_Release_Apr2024.txt"


def pdf_report():
    st = getSampleStyleSheet()
    doc = SimpleDocTemplate(str(OUT / F_PDF), pagesize=A4)
    el = [Paragraph(f"{CO}", st["Title"]), Paragraph("Sustainability Report FY2023-24", st["Heading2"]),
          Paragraph(f"Company: {CO}", st["Normal"]),
          Paragraph("Reporting period: FY2023-24 (1 April 2023 to 31 March 2024). Boundary: consolidated.", st["Normal"]), Spacer(1, 10),
          Paragraph("Veridian operates the Pune Plant and the Coimbatore Plant. Total number of employees was 2,450 and the number of women employees was 931 during the year.", st["Normal"]),
          Paragraph("Women employees (%) stood at 38%.", st["Normal"]),
          Paragraph("Lost time injury frequency rate (LTIFR) was 0.42 per million hours worked. There were zero work-related fatalities in FY2023-24.", st["Normal"]),
          Paragraph("Total training hours delivered to employees were 61,250.", st["Normal"]), Spacer(1, 6),
          Paragraph("Governance", st["Heading3"]),
          Paragraph("The Board of Directors comprises 9 directors, including 5 independent directors and 2 women directors.", st["Normal"]),
          Paragraph("Our Code of Conduct and Anti-Bribery Policy applies to all employees and suppliers, and a whistle-blower mechanism is available to report concerns.", st["Normal"]),
          Paragraph("There were no confirmed incidents of corruption during the year.", st["Normal"]),
          Spacer(1, 6), Paragraph("Environment", st["Heading3"]),
          Paragraph("The Coimbatore Plant operates a zero liquid discharge (ZLD) system supported by an effluent treatment plant.", st["Normal"]),
          Paragraph("Both plants are certified to ISO 45001 and ISO 14001.", st["Normal"]),
          Paragraph("Scope 3 emissions have not yet been quantified; value chain screening is planned for the next reporting cycle.", st["Normal"]),
          Spacer(1, 10), Paragraph("Table 1: Environmental and business performance", st["Heading3"])]
    data = [["Metric", "Unit", FY, PFY],
            ["Total energy consumption", "GJ", "148,320", "151,900"],
            ["Water consumption", "kL", "41,300", "43,050"],
            ["Water discharge", "kL", "13,600", "14,200"],
            ["Total waste generated", "tonnes", "1,860", "1,925"],
            ["Waste recycled", "tonnes", "1,240", "1,180"],
            ["Revenue from operations", "INR crore", "1,845", "1,712"],
            ["Production volume", "tonnes", "9,400", "9,150"]]
    t = Table(data)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, colors.grey), ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey)]))
    el.append(t)
    doc.build(el)


def workbook():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Energy & Fuel"
    ws["A1"] = f"{CO} - Energy and fuel data {FY}"
    ws.merge_cells("A1:E1")
    ws.append([])
    ws.append(["Facility", "Metric", "Unit", FY, PFY])
    ws.append(["Pune Plant", "Electricity consumption", "MWh", 6200, 6350])
    ws.append([None, "Renewable electricity (solar)", "MWh", 2000, 1800])
    ws.append(["Coimbatore Plant", "Electricity consumption", "kWh", 4800000, 4650000])
    ws.append([None, "Diesel consumption", "litres", 31000, 33500])
    ws.append([None, "Renewable electricity", "kWh", 0, 0])
    ws.merge_cells("A4:A5")
    ws.merge_cells("A6:A8")
    w2 = wb.create_sheet("Water")
    w2.append(["Facility", "Metric", "Unit", FY])
    w2.append(["Pune Plant", "Water withdrawal", "kL", 38200])
    w2.append(["Coimbatore Plant", "Borewell supply (component)", "kL", 9000])
    w2.append(["Coimbatore Plant", "Municipal supply (component)", "kL", 6500])
    w2.append(["Coimbatore Plant", "Rainwater harvested (component)", "kL", 1200])
    w2.append(["Coimbatore Plant", "Water withdrawal", "kL", "=SUM(D3:D5)"])  # formula, no cached value
    w3 = wb.create_sheet("Waste")
    w3.append(["Facility", "Metric", "Unit", FY])
    w3.append(["All plants", "Hazardous waste", "kg", 62000])
    w4 = wb.create_sheet("Archive_Draft")  # HIDDEN sheet carrying a conflicting draft figure
    w4.append(["Facility", "Metric", "Unit", FY, "Basis"])
    w4.append(["Pune Plant", "Water withdrawal", "kL", 41500, "Estimated"])
    w4.sheet_state = "hidden"
    for w in (ws, w2, w3, w4):
        for c in w[1 if w is not ws else 3]:
            c.font = Font(bold=True)
    wb.save(OUT / F_XLS)


def word():
    d = docx.Document()
    d.add_heading("Human Capital and Governance Disclosures - FY2023-24", 1)
    d.add_paragraph(f"Company: {CO}")
    d.add_paragraph("Equal Opportunity and Diversity Policy: the company prohibits discrimination in recruitment, pay and promotion.")
    d.add_paragraph("Employee wellbeing programmes were extended to both plants.")
    t = d.add_table(rows=1, cols=4)
    for i, h in enumerate(["Indicator", "Unit", FY, PFY]):
        t.rows[0].cells[i].text = h
    for row in [("Total employees", "Number", "2,450", "2,380"), ("Female employees", "Number", "931", "884"),
                ("Training hours", "hours", "61,250", "58,400"), ("Data breaches", "Number", "1", "0"),
                ("Corruption incidents", "Number", "0", "0"), ("Fatalities", "Number", "0", "0")]:
        cells = t.add_row().cells
        for i, v in enumerate(row):
            cells[i].text = v
    d.save(OUT / F_DOC)


def scanned():
    lines = ["VERIDIAN TEXTILES LIMITED - Pune Plant", "Fuel consumption record FY2023-24", "",
             "Diesel consumption: 52,000 litres", "Natural gas consumption: 215,000 m3", "", "Verified by: Plant Engineer"]
    img = Image.new("RGB", (1240, 700), "white")
    dr = ImageDraw.Draw(img)
    f = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 38)
    y = 60
    for ln in lines:
        dr.text((60, y), ln, fill="black", font=f)
        y += 70
    img.save(OUT / F_SCAN, "PDF", resolution=150.0)
    (GT / "ocr_text.json").write_text(json.dumps({F_SCAN: "\n".join(l for l in lines if l)}, indent=1))


def press():
    (OUT / F_PR).write_text(
        f"PRESS RELEASE - 12 April 2024\n{CO} publishes FY2023-24 sustainability highlights\n\n"
        "Lost time injury frequency rate (LTIFR) was 0.42 per million hours worked.\n"
        "Women employees (%) reached 40% of the workforce in FY2023-24.\n"
        "Total energy consumption fell to 148,320 GJ in FY2023-24.\n", encoding="utf-8")


# ------------------------------------------------------------------ labelled facts
def V(metric, norm, year=FY, fac=None, doc=F_PDF):  # expected extractable value
    return dict(metric=metric, norm_value=norm, year=year, facility=fac, doc=doc)


EXPECTED_METRICS = {
    F_PDF: [V("total_employees", 2450), V("female_employees", 931), V("female_employee_pct", 38), V("ltifr", 0.42), V("fatalities", 0),
            V("training_hours", 61250), V("board_size", 9), V("independent_directors", 5), V("women_directors", 2),
            V("corruption_incidents", 0),
            V("total_energy_consumption", 148320), V("total_energy_consumption", 151900, PFY), V("water_consumption", 41300),
            V("water_consumption", 43050, PFY), V("water_discharge", 13600), V("water_discharge", 14200, PFY), V("waste_generated", 1860),
            V("waste_generated", 1925, PFY), V("waste_recycled", 1240), V("waste_recycled", 1180, PFY), V("revenue", 1845),
            V("revenue", 1712, PFY), V("production_volume", 9400), V("production_volume", 9150, PFY)],
    F_XLS: [V("electricity_consumption", 6200000, FY, "pune", F_XLS), V("electricity_consumption", 6350000, PFY, "pune", F_XLS),
            V("renewable_electricity", 2000000, FY, "pune", F_XLS), V("renewable_electricity", 1800000, PFY, "pune", F_XLS),
            V("electricity_consumption", 4800000, FY, "coimbatore", F_XLS), V("electricity_consumption", 4650000, PFY, "coimbatore", F_XLS),
            V("diesel_consumption", 31000, FY, "coimbatore", F_XLS), V("diesel_consumption", 33500, PFY, "coimbatore", F_XLS),
            V("renewable_electricity", 0, FY, "coimbatore", F_XLS), V("renewable_electricity", 0, PFY, "coimbatore", F_XLS), V("water_withdrawal", 38200, FY, "pune", F_XLS),
            V("water_withdrawal", 16700, FY, "coimbatore", F_XLS), V("hazardous_waste", 62, FY, None, F_XLS),
            V("water_withdrawal", 41500, FY, "pune", F_XLS)],
    F_DOC: [V("total_employees", 2450, FY, None, F_DOC), V("total_employees", 2380, PFY, None, F_DOC), V("female_employees", 931, FY, None, F_DOC),
            V("female_employees", 884, PFY, None, F_DOC), V("training_hours", 61250, FY, None, F_DOC), V("training_hours", 58400, PFY, None, F_DOC),
            V("data_breaches", 1, FY, None, F_DOC), V("data_breaches", 0, PFY, None, F_DOC), V("corruption_incidents", 0, FY, None, F_DOC),
            V("corruption_incidents", 0, PFY, None, F_DOC), V("fatalities", 0, FY, None, F_DOC), V("fatalities", 0, PFY, None, F_DOC)],
    F_SCAN: [V("diesel_consumption", 52000, FY, "pune", F_SCAN), V("natural_gas_consumption", 215000, FY, "pune", F_SCAN)],
    F_PR: [V("ltifr", 0.42, FY, None, F_PR), V("female_employee_pct", 40, FY, None, F_PR), V("total_energy_consumption", 148320, FY, None, F_PR)],
}
EXPECTED_METRICS[F_PDF] = [m for m in EXPECTED_METRICS[F_PDF]]  # corruption narrative ("no confirmed incidents") is not a numeric value

# question bank: (qid, [phrasings], expectation)
#  expectation: ("value", metric, norm, year, facility, doc) | ("yes", topic, doc) | ("insufficient",) | ("conflict", metric)
Q = [
    ("employees", ["What is the total number of employees?", "Employee headcount at the end of the year", "Please state the size of your workforce (number of people on payroll)"], ("value", "total_employees", 2450, FY, None, F_PDF)),
    ("women", ["How many women employees does the company have?", "Number of female workforce members", "Count of women on the company payroll"], ("value", "female_employees", 931, FY, None, F_PDF)),
    ("women_pct", ["What percentage of employees are women?", "Gender diversity: share of women in workforce (%)", "Female representation in the workforce"], ("conflict", "female_employee_pct")),
    ("ltifr", ["What is the Lost Time Injury Frequency Rate (LTIFR)?", "Report your injury frequency rate for the year", "Lost-time injury rate per million hours worked"], ("value", "ltifr", 0.42, FY, None, F_PDF)),
    ("fatal", ["How many work-related fatalities occurred?", "Number of workplace deaths", "Total employee fatalities in the reporting year"], ("value", "fatalities", 0, FY, None, F_PDF)),
    ("train", ["Total training hours provided to employees", "How many hours of employee training were delivered?", "Report learning and development hours for the year"], ("value", "training_hours", 61250, FY, None, F_PDF)),
    ("board", ["What is the size of the board?", "Total number of directors on the board", "How many members sit on your Board of Directors?"], ("value", "board_size", 9, FY, None, F_PDF)),
    ("indep", ["How many independent directors are on the board?", "Number of independent non-executive directors", "Provide the count of independent board members"], ("value", "independent_directors", 5, FY, None, F_PDF)),
    ("wdir", ["How many women directors are on the board?", "Number of female board members", "Women on the board - how many?"], ("value", "women_directors", 2, FY, None, F_PDF)),
    ("corrupt", ["Number of confirmed incidents of corruption or bribery", "How many corruption cases were reported?", "Report anti-corruption incidents during the year"], ("value", "corruption_incidents", 0, FY, None, F_DOC)),
    ("breach", ["How many data breaches occurred?", "Number of cybersecurity incidents", "Report information security breaches in the period"], ("value", "data_breaches", 1, FY, None, F_DOC)),
    ("energy", ["What was the total energy consumption?", "Total energy used by the organisation in the reporting year", "State the energy consumed (GJ)"], ("value", "total_energy_consumption", 148320, FY, None, F_PDF)),
    ("energy_py", ["What was the total energy consumption in FY2022-23?", "Energy consumption for the previous year FY2022-23", "Report energy used in FY2022-23"], ("value", "total_energy_consumption", 151900, PFY, None, F_PDF)),
    ("water", ["What is the total water consumption?", "Water consumed during the year", "Report total water usage (kL)"], ("value", "water_consumption", 41300, FY, None, F_PDF)),
    ("discharge", ["Total volume of water discharged", "How much treated effluent was discharged?", "Water discharge in the reporting year"], ("value", "water_discharge", 13600, FY, None, F_PDF)),
    ("waste", ["Total waste generated", "How much waste did the company generate?", "Report total waste produced in tonnes"], ("value", "waste_generated", 1860, FY, None, F_PDF)),
    ("recycled", ["How much waste was recycled?", "Waste diverted from disposal through recycling", "Quantity of recycled waste"], ("value", "waste_recycled", 1240, FY, None, F_PDF)),
    ("haz", ["How much hazardous waste was generated?", "Hazardous waste quantity", "Report hazardous waste generated (tonnes)"], ("value", "hazardous_waste", 62, FY, None, F_XLS)),
    ("rev", ["What is the revenue from operations?", "Total turnover for the year", "Report net revenue (INR crore)"], ("value", "revenue", 1845, FY, None, F_PDF)),
    ("prod", ["What is the total production volume?", "Total production output in tonnes", "How much product was manufactured?"], ("value", "production_volume", 9400, FY, None, F_PDF)),
    ("elec_pune", ["Electricity consumption at the Pune Plant", "How much grid electricity did the Pune facility use?", "Pune site power consumption"], ("value", "electricity_consumption", 6200000, FY, "pune", F_XLS)),
    ("elec_cbe", ["Electricity consumption at the Coimbatore Plant", "How much electricity did the Coimbatore facility consume?", "Coimbatore site electricity use"], ("value", "electricity_consumption", 4800000, FY, "coimbatore", F_XLS)),
    ("renew_pune", ["Renewable electricity consumed at the Pune Plant", "How much solar power did the Pune site use?", "Pune plant renewable energy consumption"], ("value", "renewable_electricity", 2000000, FY, "pune", F_XLS)),
    ("diesel_pune", ["Diesel consumption at the Pune Plant", "How much diesel did the Pune facility consume?", "Pune site diesel used"], ("value", "diesel_consumption", 52000, FY, "pune", F_SCAN)),
    ("diesel_cbe", ["Diesel consumption at the Coimbatore Plant", "How much diesel did the Coimbatore facility consume?", "Coimbatore site diesel used"], ("value", "diesel_consumption", 31000, FY, "coimbatore", F_XLS)),
    ("gas_pune", ["Natural gas consumption at the Pune Plant", "How much natural gas did the Pune facility use?", "Pune site natural gas consumed"], ("value", "natural_gas_consumption", 215000, FY, "pune", F_SCAN)),
    ("wd_pune", ["Water withdrawal at the Pune Plant", "How much water was withdrawn at the Pune facility?", "Pune site water drawn"], ("conflict", "water_withdrawal")),
    ("wd_cbe", ["Water withdrawal at the Coimbatore Plant", "How much water was withdrawn at the Coimbatore facility?", "Coimbatore site water drawn"], ("value", "water_withdrawal", 16700, FY, "coimbatore", F_XLS)),
    ("scope1", ["What are your Scope 1 GHG emissions?", "Report direct greenhouse gas emissions (Scope 1) in tCO2e", "Total Scope 1 emissions for the year"], ("value", "scope1_emissions", 656.5696, FY, None, "calc")),
    ("scope2l", ["What are your Scope 2 location-based emissions?", "Report Scope 2 emissions (location-based)", "Indirect emissions from purchased electricity, location-based"], ("value", "scope2_location", 7997.0, FY, None, "calc")),
    ("scope2m", ["What are your Scope 2 market-based emissions?", "Report Scope 2 emissions (market-based)", "Indirect emissions from purchased electricity, market-based"], ("value", "scope2_market", 6543.0, FY, None, "calc")),
    ("scope3", ["What are your Scope 3 emissions?", "Report value chain (Scope 3) greenhouse gas emissions", "Total other indirect Scope 3 emissions in tCO2e"], ("insufficient",)),
    ("p_anticorr", ["Does the company have an anti-corruption or anti-bribery policy?", "Is there a code of conduct and whistle-blower mechanism?", "Describe your ethics and anti-bribery framework"], ("yes", "anti_corruption_policy", F_PDF)),
    ("p_ohs", ["Does the company have an occupational health and safety management system?", "Are your plants certified to ISO 45001?", "Describe your workplace health and safety certification"], ("yes", "health_safety_policy", F_PDF)),
    ("p_env", ["Does the company have an environmental management certification (ISO 14001)?", "Is there an environmental or climate policy?", "Describe your environmental management system"], ("yes", "environment_policy", F_PDF)),
    ("p_div", ["Does the company have a diversity and equal opportunity policy?", "Is there a non-discrimination policy?", "Describe your diversity and inclusion approach"], ("yes", "diversity_policy", F_DOC)),
    ("p_zld", ["Does any plant operate zero liquid discharge or effluent treatment?", "Is there a water recycling or ZLD system?", "Describe your water management and effluent treatment"], ("yes", "water_management", F_PDF)),
    ("p_hr", ["Does the company have a human rights policy?", "Is there a policy on child labour and forced labour?", "Describe your human rights due diligence"], ("insufficient",)),
    ("p_priv", ["Does the company have a data privacy or cybersecurity policy?", "Is the organisation ISO 27001 certified?", "Describe your information security framework"], ("insufficient",)),
    ("p_board", ["Does the board have a sustainability committee?", "Is there an ESG committee overseeing sustainability?", "Describe board oversight of ESG"], ("insufficient",)),
    ("x_bio", ["What was the impact on biodiversity at your sites?", "Describe biodiversity impact assessments", "Hectares of habitat restored"], ("insufficient",)),
    ("x_plastic", ["Total plastic packaging used", "Quantity of plastic waste in tonnes", "Plastic packaging weight"], ("insufficient",)),
    ("x_compl", ["Number of customer complaints received", "How many consumer complaints were filed?", "Customer complaints pending resolution"], ("insufficient",)),
    ("int_rev", ["What is the combined Scope 1 and Scope 2 intensity per rupee crore of revenue?", "GHG emissions intensity per INR crore turnover", "Emission intensity (Scope 1+2 location-based per INR crore)"], ("value", "intensity_revenue", 4.6903, FY, None, "calc")),
    ("int_prod", ["What is the GHG emission intensity per tonne of production?", "Emissions per tonne of product manufactured", "Scope 1+2 location-based tCO2e per tonne produced"], ("value", "intensity_production", 0.9206, FY, None, "calc")),
]


def questionnaires():
    gt = []
    rows_a, rows_b = [], []
    for i, (qid, ph, exp) in enumerate(Q):
        gt.append({"qid": qid, "expect": exp, "variants": ph})
        rows_a.append((f"A{i+1:03d}", ph[i % 2]))  # phrasing 1/2 alternating
        rows_b.append((f"B{i+1:03d}", ph[2]))
    json.dump(gt, open(GT / "questionnaire_truth.json", "w"), indent=1)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Supplier ESG Questionnaire"
    ws["A1"] = "Supplier ESG Assessment 2024"
    ws.append([])
    ws.append(["Ref", "Section", "Disclosure requested", "Response", "Source / comments"])  # no fixed names assumed by parser
    for ref, t in rows_a:
        ws.append([ref, "ESG", t, None, None])
    ws.column_dimensions["C"].width = 80
    wb.save(OUT / "Questionnaire_A_supplier.xlsx")
    with open(OUT / "Questionnaire_B_investor.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["No", "Question", "Answer"])
        for ref, t in rows_b:
            w.writerow([ref, t, ""])
    # mapping from question index -> expectation for each file
    json.dump({"Questionnaire_A_supplier.xlsx": [r[0] for r in rows_a], "Questionnaire_B_investor.csv": [r[0] for r in rows_b]},
              open(GT / "questionnaire_files.json", "w"), indent=1)

    # 1,000-question stress questionnaire built from all variants + facility/year recombinations
    random.seed(7)
    big = []
    allq = [(qid, p, exp) for qid, ph, exp in Q for p in ph]
    while len(big) < 1000:
        qid, p, exp = random.choice(allq)
        big.append((qid, p))
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["#", "Question", "Answer"])
    for i, (qid, p) in enumerate(big, 1):
        ws.append([i, p, None])
    wb.save(OUT / "Questionnaire_STRESS_1000.xlsx")
    json.dump([qid for qid, _ in big], open(GT / "stress_qids.json", "w"))


HOLDOUT = {
 "employees": "Indicate the aggregate count of persons employed by the entity",
 "women": "Number of employees who identify as female",
 "women_pct": "Proportion of the workforce comprising women",
 "ltifr": "Frequency rate of injuries resulting in lost working time",
 "fatal": "Reportable work-related deaths during the period",
 "train": "Aggregate hours spent on employee skill development",
 "board": "Total strength of the board of directors",
 "indep": "Count of non-executive independent directors",
 "wdir": "Female directors serving on the board",
 "corrupt": "Confirmed cases of bribery or corruption",
 "breach": "Instances of data privacy or security breach",
 "energy": "Aggregate energy consumed across operations",
 "energy_py": "Aggregate energy consumed across operations in FY2022-23",
 "water": "Volume of water consumed in operations",
 "discharge": "Effluent or wastewater released after treatment",
 "waste": "Overall quantity of waste produced",
 "recycled": "Waste reused or recycled",
 "haz": "Quantity of hazardous waste",
 "rev": "Annual turnover of the entity",
 "prod": "Output produced by the company in the period",
 "elec_pune": "Grid power drawn at the Pune plant",
 "elec_cbe": "Grid power drawn at the Coimbatore plant",
 "renew_pune": "Renewable power consumed at Pune plant",
 "diesel_pune": "Diesel used at Pune plant",
 "diesel_cbe": "Diesel used at Coimbatore plant",
 "gas_pune": "Natural gas used at Pune plant",
 "wd_pune": "Water drawn at Pune plant",
 "wd_cbe": "Water drawn at Coimbatore plant",
 "scope1": "Direct GHG emissions from owned sources (Scope 1)",
 "scope2l": "Purchased electricity emissions, location-based method (Scope 2)",
 "scope2m": "Purchased electricity emissions, market-based method (Scope 2)",
 "scope3": "Indirect value chain emissions (Scope 3)",
 "p_anticorr": "Is there a policy against bribery and corruption?",
 "p_ohs": "Do you operate a certified occupational safety management system?",
 "p_env": "Is an environmental management system in place?",
 "p_div": "Is there a policy promoting workplace diversity and equal opportunity?",
 "p_zld": "Do you treat effluent through a zero liquid discharge or treatment plant?",
 "p_hr": "Does the entity have a policy on human rights?",
 "p_priv": "Is there a policy on data protection and cyber security?",
 "p_board": "Is sustainability oversight assigned to a board committee?",
 "x_bio": "Describe actions taken to protect biodiversity",
 "x_plastic": "Weight of plastic used in packaging",
 "x_compl": "Complaints received from customers during the year",
 "int_rev": "Combined Scope 1 and 2 emissions per rupee crore of turnover",
 "int_prod": "Combined Scope 1 and 2 emissions per tonne of output",
}  # written BEFORE the mapper was built; never used for tuning


HOLDOUT2 = {
 "employees": "What was the number of staff on the payroll at year end?",
 "women": "How many of your employees are women?",
 "women_pct": "Women as a share of total headcount",
 "ltifr": "Lost-time injuries per million man-hours",
 "fatal": "Were there any fatal accidents involving employees? State the number",
 "train": "How many hours of training did staff receive in total?",
 "board": "Number of seats on the board",
 "indep": "How many directors are independent?",
 "wdir": "Number of women serving as directors",
 "corrupt": "Number of bribery or corruption cases confirmed",
 "breach": "How many cyber incidents or data leaks happened?",
 "energy": "Total energy used in the year",
 "energy_py": "What was total energy used in FY2022-23?",
 "water": "How much water did operations consume?",
 "discharge": "Volume of wastewater discharged after treatment",
 "waste": "How much waste was produced in total?",
 "recycled": "Tonnes of waste that were recycled",
 "haz": "Amount of hazardous waste generated",
 "rev": "Revenue for the year",
 "prod": "How many tonnes of product did the company produce?",
 "elec_pune": "How much electricity did the Pune plant use?",
 "elec_cbe": "How much electricity did the Coimbatore plant use?",
 "renew_pune": "Pune plant: renewable electricity used",
 "diesel_pune": "Pune plant diesel usage",
 "diesel_cbe": "Coimbatore plant diesel usage",
 "gas_pune": "Pune plant natural gas usage",
 "wd_pune": "Pune plant water withdrawal volume",
 "wd_cbe": "Coimbatore plant water withdrawal volume",
 "scope1": "Scope 1 greenhouse gas emissions",
 "scope2l": "Scope 2 emissions using the location-based method",
 "scope2m": "Scope 2 emissions using the market-based method",
 "scope3": "Scope 3 greenhouse gas emissions",
 "p_anticorr": "Is there an anti-bribery policy in force?",
 "p_ohs": "Is the workplace safety system certified (e.g. ISO 45001)?",
 "p_env": "Does the company hold an ISO 14001 environmental certification?",
 "p_div": "Is there an equal-opportunity policy?",
 "p_zld": "Is any plant a zero liquid discharge facility?",
 "p_hr": "Is there a policy covering human rights?",
 "p_priv": "Does the company have an information security policy?",
 "p_board": "Does a board committee oversee ESG matters?",
 "x_bio": "What is the number of protected habitats near your sites?",
 "x_plastic": "Kilograms of single-use plastic purchased",
 "x_compl": "Number of grievances raised by customers",
 "int_rev": "Scope 1 plus Scope 2 emissions per INR crore of revenue",
 "int_prod": "Scope 1 plus Scope 2 emissions per tonne produced",
}  # HOLD-OUT D: written 7 Dec before ANY of the fixes requested after the first evaluation; frozen


HOLDOUT3 = {
 "employees": "Headcount of permanent staff as of 31 March",
 "women": "Female staff members - total number",
 "women_pct": "What fraction of the workforce is female, in percent?",
 "ltifr": "Rate of accidents causing absence from work (per million hours)",
 "fatal": "Count of employees who lost their lives at work",
 "train": "Employee training: total hours delivered",
 "board": "How big is the board of directors?",
 "indep": "Independent members on the board (count)",
 "wdir": "Female members of the board of directors",
 "corrupt": "Corruption cases substantiated during the year",
 "breach": "Number of confidentiality or data security breaches",
 "energy": "Overall energy footprint in the period (energy consumed)",
 "energy_py": "Overall energy consumed during FY2022-23",
 "water": "Water consumed across all operations",
 "discharge": "Treated effluent volume sent out of the plants",
 "waste": "Total quantity of waste generated",
 "recycled": "Quantity of waste that was recycled",
 "haz": "Hazardous waste produced during the period",
 "rev": "Turnover of the company for the financial year",
 "prod": "Total production in tonnes",
 "elec_pune": "Electricity consumed by the Pune facility",
 "elec_cbe": "Electricity consumed by the Coimbatore facility",
 "renew_pune": "Renewable energy consumed at Pune",
 "diesel_pune": "Diesel consumed at the Pune site",
 "diesel_cbe": "Diesel consumed at the Coimbatore site",
 "gas_pune": "Natural gas consumed at the Pune site",
 "wd_pune": "Water withdrawn at the Pune site",
 "wd_cbe": "Water withdrawn at the Coimbatore site",
 "scope1": "Gross Scope 1 emissions (tCO2e)",
 "scope2l": "Gross Scope 2 emissions, location-based (tCO2e)",
 "scope2m": "Gross Scope 2 emissions, market-based (tCO2e)",
 "scope3": "Gross Scope 3 emissions (tCO2e)",
 "p_anticorr": "Does the organisation maintain a policy on corruption and bribery?",
 "p_ohs": "Is the occupational health and safety system externally certified?",
 "p_env": "Is the environmental management system certified?",
 "p_div": "Has the company adopted a diversity and inclusion policy?",
 "p_zld": "Is effluent treated through zero liquid discharge?",
 "p_hr": "Has the company adopted a human rights policy?",
 "p_priv": "Is there a data protection and privacy policy?",
 "p_board": "Does the board have an ESG or sustainability committee?",
 "x_bio": "Describe your biodiversity conservation programmes",
 "x_plastic": "Total weight of plastic packaging",
 "x_compl": "Customer complaints received during the year",
 "int_rev": "Emission intensity: Scope 1 and 2 per INR crore of turnover",
 "int_prod": "Emission intensity: Scope 1 and 2 per tonne of production",
}  # HOLD-OUT E: written AFTER the fixes, never used for tuning; evaluated once


def holdout():
    with open(OUT / "Questionnaire_E_holdout3.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Id", "Disclosure", "Response"])
        for i, (qid, _, _) in enumerate(Q):
            w.writerow([f"E{i+1:03d}", HOLDOUT3[qid], ""])
    _holdout_d()


def _holdout_d():
    with open(OUT / "Questionnaire_D_holdout2.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Ref", "Item", "Response"])
        for i, (qid, _, _) in enumerate(Q):
            w.writerow([f"D{i+1:03d}", HOLDOUT2[qid], ""])
    _holdout_c()


def _holdout_c():
    with open(OUT / "Questionnaire_C_holdout.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Item", "Query", "Reply"])
        for i, (qid, _, _) in enumerate(Q):
            w.writerow([f"C{i+1:03d}", HOLDOUT[qid], ""])
    json.dump([r[0] for r in Q], open(GT / "holdout_qids.json", "w"))


def main():
    pdf_report(); workbook(); word(); scanned(); press(); questionnaires(); holdout()
    json.dump({k: v for k, v in EXPECTED_METRICS.items()}, open(GT / "metrics_truth.json", "w"), indent=1)
    print("dataset written to", OUT)


if __name__ == "__main__":
    main()
