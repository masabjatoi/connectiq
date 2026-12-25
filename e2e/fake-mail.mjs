// A stand-in mail server for end-to-end tests: takes any message over SMTP (2525) and lists them on
// GET /mails?to=address (8098). Nothing is delivered anywhere.
import { createServer as http } from "node:http";
import { createServer as tcp } from "node:net";

const mails = [];

tcp((socket) => {
  let buffer = "";
  let to = [];
  let data = null; // the lines of the message being received, or null between messages
  const say = (line) => socket.write(`${line}\r\n`);
  socket.on("error", () => {});
  socket.on("data", (chunk) => {
    buffer += chunk.toString("utf8");
    for (let end; (end = buffer.indexOf("\r\n")) >= 0; ) {
      const line = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      if (data) {
        if (line !== ".") data.push(line.replace(/^\.\./, "."));
        else {
          mails.push({ to, text: data.join("\n") });
          [to, data] = [[], null];
          say("250 kept");
        }
      } else if (/^RCPT TO:/i.test(line)) {
        to.push(line.match(/<(.*)>/)?.[1] ?? "");
        say("250 ok");
      } else if (/^DATA/i.test(line)) {
        data = [];
        say("354 go on");
      } else if (/^QUIT/i.test(line)) {
        say("221 bye");
        socket.end();
      } else say("250 ok");
    }
  });
  say("220 fake mail");
}).listen(2525);

http((req, res) => {
  const url = new URL(req.url, "http://fake");
  const to = url.searchParams.get("to");
  res.writeHead(200, { "content-type": "application/json" });
  res.end(JSON.stringify(url.pathname === "/mails" ? mails.filter((m) => !to || m.to.includes(to)) : { ok: true }));
}).listen(8098, () => console.log("fake mail on 2525, list on 8098"));
