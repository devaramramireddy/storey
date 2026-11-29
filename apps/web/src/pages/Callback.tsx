import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";

import { useSession } from "../session-context";
import { Centered, Loading } from "./ui";

export default function Callback() {
  const { auth, setUser } = useSession();
  const navigate = useNavigate();
  const [failed, setFailed] = useState(false);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return; // the auth code is single-use (StrictMode runs effects twice)
    started.current = true;
    auth
      .completeSignIn()
      .then(({ user, returnTo }) => {
        if (user) setUser(user);
        navigate(returnTo, { replace: true });
      })
      .catch(() => setFailed(true));
  }, [auth, setUser, navigate]);

  if (failed) {
    return (
      <Centered>
        <p role="alert">Sign-in did not complete. Please try again.</p>
        <a className="underline" href="/">
          Back to start
        </a>
      </Centered>
    );
  }
  return <Loading />;
}
