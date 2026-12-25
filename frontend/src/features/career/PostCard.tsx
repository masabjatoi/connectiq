import { CommentOutlined, EditOutlined, LikeOutlined, LinkOutlined, SolutionOutlined } from "@ant-design/icons";
import { Avatar, Button, Image, Space, Tag, Typography } from "antd";
import { useState } from "react";
import { Link } from "react-router-dom";

import { api } from "../../api/client";
import type { SavedItem } from "../../api/types";
import { showDate } from "../../lib/dates";
import { linkify } from "../../lib/linkify";

/** Text with its line breaks and links, cut to a few lines until you ask for the rest. */
function PostText({ text }: { text: string }) {
  const long = text.length > 320 || text.split("\n").length > 6;
  const [open, setOpen] = useState(!long);
  return (
    <div>
      <div className={`post-text${open ? "" : " is-cut"}`}>
        {linkify(text).map((p, i) =>
          p.href ? (
            <a key={i} href={p.href} target="_blank" rel="noreferrer">
              {p.text}
            </a>
          ) : (
            <span key={i}>{p.text}</span>
          ),
        )}
      </div>
      {long && (
        <button type="button" className="post-more" aria-expanded={open} onClick={() => setOpen(!open)}>
          {open ? "See less" : "See more"}
        </button>
      )}
    </div>
  );
}

/** One saved item, laid out like LinkedIn shows a saved post: who, what they said, the pictures, and your note. */
export function PostCard({ item, onEdit, onTrack }: { item: SavedItem; onEdit: () => void; onTrack: () => void }) {
  const post = item.data.post;
  const media = (role: string) => item.media.filter((m) => m.role === role).map((m) => api.savedMediaUrl(m.id));
  const [avatar] = media("avatar");
  const [linkPicture] = media("link");
  const images = media("image");
  const name = item.author ?? post?.author ?? (item.kind === "post" ? "LinkedIn post" : (item.title ?? "Untitled"));
  const isPost = item.kind === "post";
  const dates = [post?.posted_at ? `Posted ${showDate(post.posted_at)}` : null, item.saved_at ? `Saved ${showDate(item.saved_at)}` : null].filter(Boolean).join(" · ");
  return (
    <article className="post-card">
      <header className="post-head">
        {isPost && (
          <Avatar size={48} src={avatar} alt="">
            {name.charAt(0).toUpperCase()}
          </Avatar>
        )}
        <div className="post-who">
          <div className="post-name">
            {post?.author_url ? (
              <a href={post.author_url} target="_blank" rel="noreferrer">
                {name}
              </a>
            ) : (
              name
            )}
          </div>
          {post?.author_headline && <div className="post-headline">{post.author_headline}</div>}
          <div className="post-dates">{dates}</div>
        </div>
        {post?.hiring && <Tag color="blue">Hiring</Tag>}
      </header>

      {isPost && item.title && <Typography.Text strong>{item.title}</Typography.Text>}
      {item.body ? (
        <PostText text={item.body} />
      ) : (
        isPost && (
          <Typography.Text type="secondary">
            {item.content_status === "unavailable" ? "LinkedIn doesn't show this post publicly, or it was deleted. The link may still open for you." : "Only the link is saved so far."}
          </Typography.Text>
        )
      )}
      {!item.body && item.summary && <PostText text={item.summary} />}
      {post?.partial && <Typography.Text type="secondary">LinkedIn only shows the start of this post publicly.</Typography.Text>}

      {post?.repost && (
        <div className="post-quote">
          <div className="post-headline">{post.repost.author ? `Reposted from ${post.repost.author}` : "Reposted"}</div>
          <PostText text={post.repost.text} />
        </div>
      )}
      {images.length > 0 && (
        <Image.PreviewGroup>
          <div className={`post-images${images.length > 1 ? " is-grid" : ""}`}>
            {images.map((src, i) => (
              <Image key={src} src={src} alt={`Picture ${i + 1} from ${name}'s post`} loading="lazy" />
            ))}
          </div>
        </Image.PreviewGroup>
      )}
      {post?.link && (
        <a className="post-link" href={post.link.url} target="_blank" rel="noreferrer">
          {linkPicture && <img src={linkPicture} alt="" loading="lazy" />}
          <span>{post.link.title ?? post.link.url}</span>
        </a>
      )}

      {item.notes && (
        <div className="post-note">
          <strong>Your note</strong>
          <div className="post-text">{item.notes}</div>
        </div>
      )}

      <footer className="post-foot">
        <span className="post-counts">
          {post?.likes !== undefined && (
            <span>
              <LikeOutlined /> {post.likes.toLocaleString()}
            </span>
          )}
          {post?.comments !== undefined && (
            <span>
              <CommentOutlined /> {post.comments.toLocaleString()}
            </span>
          )}
        </span>
        <Space wrap size={4}>
          {item.opportunity ? (
            <Link to={`/opportunities?open=${item.opportunity.id}`}>
              <SolutionOutlined /> In Opportunities
            </Link>
          ) : (
            item.url && (
              <Button type="text" size="small" icon={<SolutionOutlined />} onClick={onTrack}>
                Track as opportunity
              </Button>
            )
          )}
          <Button type="text" size="small" icon={<EditOutlined />} onClick={onEdit}>
            {isPost ? (item.notes ? "Edit note" : "Add note") : "Open"}
          </Button>
          {item.url && (
            <Button type="text" size="small" icon={<LinkOutlined />} href={item.url} target="_blank" rel="noreferrer">
              {isPost ? "Open on LinkedIn" : "Open link"}
            </Button>
          )}
        </Space>
      </footer>
    </article>
  );
}
