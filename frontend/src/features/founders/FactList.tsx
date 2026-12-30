/** Label and value pairs; a pair without a value is left out. */
export function FactList({ lines }: { lines: [string, string | null | undefined][] }) {
  return (
    <dl className="founder-facts">
      {lines.map(([label, value]) =>
        value ? (
          <div key={label}>
            <dt>{label}</dt>
            <dd>{value}</dd>
          </div>
        ) : null,
      )}
    </dl>
  );
}
