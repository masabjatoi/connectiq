import { ArrowLeftOutlined } from "@ant-design/icons";
import { Card } from "antd";
import type { CardProps } from "antd";
import { createContext, useContext } from "react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { page } from "../app/pages";

interface HeaderProps {
  /** A registered page: its title and description come from the page list. */
  path?: string;
  title?: ReactNode;
  description?: ReactNode;
  /** Buttons for the page's main actions, on the right. */
  extra?: ReactNode;
  /** A link back to the list this page belongs to. */
  back?: { to: string; label: string };
}

/** True inside a tab of another page: that page already shows the title, so a header here keeps only its line and actions. */
export const InTabContext = createContext(false);

/** Every page starts the same way: what it is, one line on what it's for, and its main actions. */
export function PageHeader({ path, title, description, extra, back }: HeaderProps) {
  const inTab = useContext(InTabContext);
  const info = path ? page(path) : null;
  if (inTab) {
    const line = description ?? info?.description;
    if (!line && !extra) return null;
    return (
      <div className="tab-header">
        {line && <p className="page-description">{line}</p>}
        {extra && <div className="page-actions">{extra}</div>}
      </div>
    );
  }
  return (
    <header className="page-header">
      <div className="page-header-text">
        {back && (
          <Link to={back.to} className="page-back">
            <ArrowLeftOutlined /> {back.label}
          </Link>
        )}
        <h1 className="page-title">{title ?? info?.title}</h1>
        {(description ?? info?.description) && <p className="page-description">{description ?? info?.description}</p>}
      </div>
      {extra && <div className="page-actions">{extra}</div>}
    </header>
  );
}

interface SectionProps extends Omit<CardProps, "title"> {
  title: ReactNode;
  /** One short line under the title: what this section shows or does. */
  description?: ReactNode;
}

/** A card whose title says what it is and, in one quiet line, what it's for. */
export function Section({ title, description, children, className, ...rest }: SectionProps) {
  return (
    <Card
      {...rest}
      className={["section", className].filter(Boolean).join(" ")}
      title={
        <div className="section-head">
          <div className="section-title">{title}</div>
          {description && <div className="section-description">{description}</div>}
        </div>
      }
    >
      {children}
    </Card>
  );
}

/** For a card that keeps its own layout: a title with one quiet line on what it's for. Add className="section". */
export function SectionTitle({ title, description }: { title: ReactNode; description?: ReactNode }) {
  return (
    <div className="section-head">
      <div className="section-title">{title}</div>
      {description && <div className="section-description">{description}</div>}
    </div>
  );
}
