# Attendance Reporting Guide

This document explains the three types of attendance reports available in the Face Recognition Attendance System.

## Overview

The system generates three different report types to meet various staffing and administrative needs:

1. **Hourly Report** - Period-wise attendance (for individual periods or all periods in a day)
2. **Daily Report** - Complete attendance status for all students across all periods for a single day
3. **Weekly Summary Report** - Comprehensive weekly statistics with attendance percentages

---

## 1. Hourly Report

### Purpose
Generate attendance data for each hour/period separately. Perfect for:
- Individual period staff who need to track their specific class attendance
- Period-wise analysis of student attendance patterns
- Hourly timesheets for each staff member

### Available Options

**Single Period Report:**
- Shows attendance for ONE specific period (1-8) on a selected date
- Lists all students with their presence status for that period
- Includes summary: Present count, Absent count, Total count
- Best for: Quick period-specific analysis

**All Periods Report:**
- Shows attendance for ALL 8 periods on a selected date
- Each period is presented separately with its own summary
- Good for: Daily overview of all period attendance

### How to Access

1. Navigate to **"Hourly Report"** section on the dashboard
2. Select a date from the date picker
3. Choose:
   - **"Download Single Period"** → Enter period number (1-8)
   - **"Download All Periods"** → Downloads all 8 periods in one file

### CSV Format Example (Single Period)

```
HOURLY ATTENDANCE REPORT - Period 2
Date: 2026-04-30
Time: 09:45 AM - 10:25 AM

Student Name,Status
S001,Present
S002,Absent
S003,Present
...
Summary
Present,25
Absent,33
Total,58
```

---

## 2. Daily Report

### Purpose
Complete attendance snapshot for a single day. Shows:
- Which students are Present/Absent/Not Marked for each period
- Per-period summary statistics
- Perfect for: Daily classroom monitoring and staff records

### How to Use

1. Navigate to **"Daily Report"** section on the dashboard
2. Select a date from the date picker
3. Click **"Download Daily Report"**
4. The CSV will include:
   - All student names in first column
   - Attendance status (Present/Absent/Not Marked) for each of the 8 periods
   - Summary section with Present/Absent/Not Marked counts per period

### CSV Format Example

```
DAILY ATTENDANCE REPORT
Date: 2026-04-30

Student Name,Period 1(09:00 AM-09:40 AM),Period 2(09:45 AM-10:25 AM),...Period 8(04:20 PM-05:00 PM)
S001,Present,Absent,Present,....
S002,Present,Present,Absent,...
...

SUMMARY
Period 1,Present: 45, Absent: 13, Not Marked: 0
Period 2,Present: 42, Absent: 16, Not Marked: 0
...
```

### Use Cases

- End of day reconciliation
- Staff attendance verification
- Identifying persistent absentees per period
- Monthly attendance sheets for records

---

## 3. Weekly Summary Report

### Purpose
Comprehensive statistical overview of a full week. Includes:
- Individual student attendance percentages
- Total present/absent counts per student
- Class-wide average attendance percentage
- Overall statistics

### How to Use

1. Navigate to **"Weekly Summary Report"** section
2. Select an **End Date** (the report will cover 7 days ending on this date)
3. Click **"Download Weekly Report"**
4. CSV includes detailed breakdown for each student plus class statistics

### CSV Format Example

```
WEEKLY ATTENDANCE SUMMARY
Period: 2026-04-24 to 2026-04-30

Student Name,Present,Absent,Total Classes,Attendance %
S001,32,24,56,57.14%
S002,45,11,56,80.36%
...

CLASS STATISTICS
Total Students,58
Total Classes (all periods),448
Overall Present,385
Overall Absent,63
Class Average Attendance %,85.94%
```

### Use Cases

- Weekly staff reports
- Administrative monitoring
- Student performance assessment
- Parent-teacher communication
- Identifying trends in attendance

---

## API Endpoints

If you need to access reports programmatically:

### Hourly Report
```
GET /report/hourly?date=2026-04-30&period=2
GET /report/hourly?date=2026-04-30  (all periods)
```

### Daily Report
```
GET /report/daily?date=2026-04-30
```

### Weekly Report
```
GET /report/weekly?end_date=2026-04-30
```

---

## Report Schedule Configuration

The 8 periods are configured as follows:

```
Period 1:  09:00 AM - 09:40 AM
Period 2:  09:45 AM - 10:25 AM
Period 3:  10:30 AM - 11:10 AM
Period 4:  11:15 AM - 11:55 AM
[Lunch Break: 12:30 PM - 1:30 PM]
Period 5:  02:05 PM - 02:45 PM
Period 6:  02:50 PM - 03:30 PM
Period 7:  03:35 PM - 04:15 PM
Period 8:  04:20 PM - 05:00 PM
```

To modify these, edit the `PERIOD_SCHEDULE` variable in `app.py`.

---

## Tips & Best Practices

1. **Download Regularly**: Generate daily reports at the end of each school day for record-keeping
2. **Weekly Review**: Use weekly summaries for progress tracking and trend analysis
3. **Period Specific**: Staff can download individual period reports for their specific class times
4. **Backup**: Keep regular backups of generated reports in a secure location
5. **Date Format**: Always use YYYY-MM-DD format in URLs or ensure the date picker is used

---

## Troubleshooting

**Issue**: Report shows "Not Marked" for all students in a period
- **Solution**: Ensure attendance was taken for that period. Check if the attendance system was running during that time.

**Issue**: Report is blank or missing data
- **Solution**: Verify that the date selected is correct and attendance data exists for that date.

**Issue**: Can't select a date
- **Solution**: Use the date picker widget on the dashboard. Format must be YYYY-MM-DD.

---

## Data Quality Notes

- **Present**: Student was marked as present during the period
- **Absent**: Student was marked as absent during the period (either manually or auto-marked at period end)
- **Not Marked**: No attendance record was created for the student in that period (system may not have been running)

---

## Support

For questions or issues with reports, contact your system administrator.

Last Updated: April 30, 2026
