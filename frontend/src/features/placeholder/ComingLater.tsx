import { Card, Result, Typography } from "antd";

/** An honest empty page for a section that a later phase builds. Shows no made-up numbers. */
export function ComingLater({ title, phase, what }: { title: string; phase: string; what: string }) {
  return (
    <Card>
      <Typography.Title level={3}>{title}</Typography.Title>
      <Result status="info" title={`Not built yet: planned for ${phase}`} subTitle={what} />
    </Card>
  );
}
