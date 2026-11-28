import { useSession } from "../session-context";
import { buttonClass, Centered, secondaryButtonClass } from "./ui";

export default function Landing() {
  const { auth } = useSession();
  return (
    <Centered>
      <h1 className="text-4xl font-semibold tracking-tight">Storey</h1>
      <p className="text-slate-600">Your data, beautifully told. Just ask.</p>
      <div className="flex flex-wrap justify-center gap-3">
        <button type="button" className={buttonClass} onClick={() => void auth.signIn()}>
          Sign in
        </button>
        <button type="button" className={secondaryButtonClass} onClick={() => void auth.signUp()}>
          Create an account
        </button>
      </div>
    </Centered>
  );
}
