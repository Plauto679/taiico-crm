import * as XLSX from 'xlsx';

export const exportToExcel = (data: any[], fileName: string, hyperlinkColumns: string[] = []) => {
    // Create a new workbook
    const workbook = XLSX.utils.book_new();

    // Convert data to worksheet
    const worksheet = XLSX.utils.json_to_sheet(data);

    // Keep the URL visible and clickable in explicitly requested columns.
    const headers = Object.keys(data[0] ?? {});
    for (const header of hyperlinkColumns) {
        const column = headers.indexOf(header);
        if (column < 0) continue;
        data.forEach((row, index) => {
            const url = row[header];
            if (typeof url !== 'string' || !/^https?:\/\//i.test(url)) return;
            const cell = worksheet[XLSX.utils.encode_cell({ r: index + 1, c: column })];
            if (cell) cell.l = { Target: url };
        });
    }

    // Add worksheet to workbook
    XLSX.utils.book_append_sheet(workbook, worksheet, 'Sheet1');

    // Write workbook and trigger download
    XLSX.writeFile(workbook, fileName);
};
