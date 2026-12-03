import { Col, DatePicker, Input, Row, Select } from "antd";
import dayjs from "dayjs";

import type { Category, MissingField, ResultFilters } from "../../api/types";

interface Props {
  value: ResultFilters;
  onChange: (next: ResultFilters) => void;
  categories: Category[];
  levels: Category[];
  showMissing?: boolean;
}

const EMAIL_OPTIONS = [
  { label: "Any", value: "any" },
  { label: "With email", value: "with" },
  { label: "Without email", value: "without" },
];

const MISSING_OPTIONS: { label: string; value: MissingField }[] = [
  { label: "Company", value: "company" },
  { label: "Position", value: "position" },
  { label: "Email", value: "email" },
  { label: "Profile URL", value: "profile_url" },
];

/** The filter fields, used before processing and again on the results. */
export function FilterControls({ value, onChange, categories, levels, showMissing = false }: Props) {
  const emailValue = value.has_email === undefined ? "any" : value.has_email ? "with" : "without";
  return (
    <Row gutter={[12, 12]}>
      <Col xs={24} md={12}>
        <label className="ciq-label">Categories</label>
        <Select
          mode="multiple"
          optionFilterProp="label"
          allowClear
          placeholder="All categories"
          style={{ width: "100%" }}
          value={value.categories}
          options={categories.map((c) => ({ label: c.label, value: c.key }))}
          onChange={(categoriesValue: string[]) => onChange({ ...value, categories: categoriesValue })}
          aria-label="Categories"
        />
      </Col>
      <Col xs={24} md={12}>
        <label className="ciq-label">Seniority</label>
        <Select
          mode="multiple"
          optionFilterProp="label"
          allowClear
          placeholder="All levels"
          style={{ width: "100%" }}
          value={value.seniority}
          options={levels.map((l) => ({ label: l.label, value: l.key }))}
          onChange={(seniority: string[]) => onChange({ ...value, seniority })}
          aria-label="Seniority"
        />
      </Col>
      <Col xs={24} md={12}>
        <label className="ciq-label">Connected between</label>
        <DatePicker.RangePicker
          style={{ width: "100%" }}
          allowEmpty={[true, true]}
          value={[value.connected_from ? dayjs(value.connected_from) : null, value.connected_to ? dayjs(value.connected_to) : null]}
          onChange={(range) =>
            onChange({
              ...value,
              connected_from: range?.[0] ? range[0].format("YYYY-MM-DD") : undefined,
              connected_to: range?.[1] ? range[1].format("YYYY-MM-DD") : undefined,
            })
          }
          aria-label="Connected between"
        />
      </Col>
      <Col xs={24} md={12}>
        <label className="ciq-label">Company contains</label>
        <Input
          allowClear
          maxLength={100}
          value={value.company ?? ""}
          onChange={(e) => onChange({ ...value, company: e.target.value || undefined })}
          aria-label="Company contains"
        />
      </Col>
      <Col xs={24} md={12}>
        <label className="ciq-label">Email</label>
        <Select
          style={{ width: "100%" }}
          value={emailValue}
          options={EMAIL_OPTIONS}
          onChange={(v) => onChange({ ...value, has_email: v === "any" ? undefined : v === "with" })}
          aria-label="Email"
        />
      </Col>
      {showMissing && (
        <Col xs={24} md={12}>
          <label className="ciq-label">Missing information</label>
          <Select
            mode="multiple"
            optionFilterProp="label"
            allowClear
            placeholder="Any"
            style={{ width: "100%" }}
            value={value.missing}
            options={MISSING_OPTIONS}
            onChange={(missing: MissingField[]) => onChange({ ...value, missing })}
            aria-label="Missing information"
          />
        </Col>
      )}
    </Row>
  );
}
