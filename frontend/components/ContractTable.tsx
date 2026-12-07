import type { TableData } from '@/types/contract';

export default function ContractTable({ table, highlight }: {
    table: TableData;
    highlight?: { row_id?: unknown; column_id?: unknown };
}) {
    return (
        <div className="overflow-x-auto my-2">
            <table className="w-full border-collapse text-sm text-left text-neutral-800">
                <thead className="bg-neutral-100">
                    <tr>{table.columns.map(c => (
                        <th key={c.id} scope="col" className="border border-neutral-300 p-2 whitespace-pre-wrap font-semibold">{c.label}</th>
                    ))}</tr>
                </thead>
                <tbody>
                    {table.rows.map(row => (
                        <tr key={row.id}>
                            {table.columns.map((col, i) => (
                                <td key={col.id} className={
                                    'border border-neutral-300 p-2 whitespace-pre-wrap align-top ' +
                                    (highlight?.row_id === row.id && highlight?.column_id === col.id
                                        ? 'bg-amber-100 font-semibold' : '')
                                }>{row.cells[i]}</td>
                            ))}
                        </tr>
                    ))}
                </tbody>
            </table>
        </div>
    );
}
