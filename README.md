# Indian Startup Funding Intelligence Dashboard

A polished Tableau Public dashboard that turns Indian startup funding data from 2020 to 2025 into an investor-style market intelligence view.

The dashboard is designed to answer simple but important questions: where capital is flowing, which sectors and cities are leading, how funding rounds are distributed, and which startups and investors are shaping the market.

## Live Dashboard

[View the dashboard on Tableau Public](https://public.tableau.com/app/profile/saideep.eedara5622/viz/Indian_Startup_Funding_2020_2025_Dashboard/ExecutiveFundingBoard)

## Dashboard Pages

### Executive Funding Board

A high-level summary view built for quick reading and presentation:

- Total capital funded
- Total deal count
- Average and median deal size
- Mega-round capital
- Quarterly funding trend
- Leading industries, cities, and round types

### Market Deep Dive

A more detailed view for exploring the market structure:

- Top investors by attributed funding
- Top startups by total funding
- Sector-level funding concentration
- City-level funding concentration

## Key Insights

- The market shows strong capital concentration, with mega-rounds contributing a major share of total funding.
- FoodTech leads the dataset by funded capital.
- Pune appears as the strongest city cluster by total funding.
- Deal sizes are highly skewed, so the dashboard uses both average and median deal values to avoid over-reading outliers.

## Repository Contents

| File | Purpose |
| --- | --- |
| `Indian_Startup_Funding_2020_2025_Dashboard.twbx` | Final packaged Tableau workbook with embedded extract data |
| `build_startup_tableau.py` | Build script that prepares summaries, creates Tableau Hyper extracts, and packages the workbook |
| `README.md` | Project documentation |

## Technical Notes

- Built for Tableau Public.
- Uses packaged `.hyper` extracts so the workbook can be published publicly.
- The final workbook is self-contained as a `.twbx` file.
- Generated build folders and local dependency downloads are intentionally excluded from Git.

## Project Goal

This project was created as a clean, presentation-ready analytics portfolio piece: not just a chart collection, but a readable funding story with executive summary metrics, market leaders, and a deeper exploration layer.
