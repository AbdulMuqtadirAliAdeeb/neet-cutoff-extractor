# NEET Cutoff Extractor

Telangana's medical counselling (KNRUHS) publishes MBBS seat allotments as long PDFs listing every admitted student. This script turns them into one table of closing ranks: the last NEET rank admitted to each college in each category.

On the 2025-26 mop-up list it reads 5,959 allotments from 62 colleges and gives 564 college and category cutoffs.

| College | Category | Closing rank | Candidates |
|---|---|---|---|
| Arundathi Institute of Medical Sciences, Dundigal | BCA | 326,427 | 8 |
| Arundathi Institute of Medical Sciences, Dundigal | BCB | 227,760 | 13 |
| Arundathi Institute of Medical Sciences, Dundigal | BCD | 190,257 | 11 |

## Use it

```
pip install -r requirements.txt
python knruhs_cutoff_extractor.py --folder path/to/pdfs
```

Put the PDF for each counselling round in one folder. The script combines them, because a later round can admit a worse rank than an earlier one. Use `--pdf file.pdf` for a single file. Results go to `output/closing_ranks.csv`.

PHO and CAP quota seats are reported in their own columns so they don't distort the regular cutoff.

Run the tests with `pip install pytest` and `pytest`.

## Limits

- It only reads the KNRUHS college-wise layout. All-India (MCC) PDFs use a different one, and the script says so rather than guessing.
- The category is the student's own, not the seat's. A BC-B student who took an open seat counts under BC-B.
- Past cutoffs are a guide, not a prediction. Check the official KNRUHS lists before making a decision.

`all_rows.csv` has one line per student, without names. It is ignored by Git, as are the PDFs, so that individual results are not republished here.
