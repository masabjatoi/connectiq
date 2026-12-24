// A stand-in for LinkedIn in end-to-end tests. It approves every sign-in and keeps posts in memory; nothing is
// published anywhere. POST /control {"next": "fail" | "hang" | "limit"} decides the answer to the next post.
import { createServer } from "node:http";

let next = null;
const posts = [];
const read = async (req) => {
  let body = "";
  for await (const chunk of req) body += chunk;
  return body;
};
const send = (res, status, json, headers = {}) => {
  res.writeHead(status, { "content-type": "application/json", ...headers });
  res.end(JSON.stringify(json));
};

createServer(async (req, res) => {
  const url = new URL(req.url, "http://fake");
  const body = await read(req);
  switch (`${req.method} ${url.pathname}`) {
    case "GET /health":
      return send(res, 200, { ok: true });
    case "GET /posts":
      return send(res, 200, posts);
    case "POST /control":
      next = JSON.parse(body).next;
      return send(res, 200, {});
    case "GET /oauth/v2/authorization": {
      const back = new URL(url.searchParams.get("redirect_uri"));
      back.searchParams.set("state", url.searchParams.get("state"));
      back.searchParams.set("code", "e2e-code");
      res.writeHead(302, { location: back.href });
      return res.end();
    }
    case "POST /oauth/v2/accessToken":
      return send(res, 200, { access_token: "e2e-token", expires_in: 5184000, scope: "openid,profile,email,w_member_social" });
    case "GET /v2/userinfo":
      return send(res, 200, { sub: "e2e-member", name: "Test Member" });
    case "POST /rest/posts": {
      const how = next;
      next = null;
      if (how === "fail") return send(res, 422, { message: "Content is a duplicate of a recent post" });
      if (how === "limit") return send(res, 429, {}, { "retry-after": "60" });
      if (how === "hang") return send(res, 500, {});
      posts.push(JSON.parse(body));
      return send(res, 201, {}, { "x-restli-id": `urn:li:share:${Date.now()}` });
    }
    default:
      return send(res, 404, { message: `no ${req.method} ${url.pathname}` });
  }
}).listen(8099, () => console.log("fake LinkedIn on 8099"));
