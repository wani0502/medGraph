import { useState } from "react";

const LOGO_SRC = "/MedGraphLogo.png";

const SIZE_CLASSES = {
  sm: "h-8 w-8 rounded-lg text-[11px]",
  md: "h-9 w-9 rounded-xl text-xs",
  lg: "h-12 w-12 rounded-2xl text-base",
};

export default function BrandLogo({ size = "md", showText = false, textClassName = "" }) {
  const [imgError, setImgError] = useState(false);
  const boxClass = SIZE_CLASSES[size] || SIZE_CLASSES.md;

  return (
    <span className="inline-flex items-center gap-2.5 shrink-0">
      {LOGO_SRC && !imgError ? (
        <img
          src={LOGO_SRC}
          alt="MedGraph logo"
          onError={() => setImgError(true)}
          className={`${boxClass} object-contain`}
        />
      ) : (
        <span
          className={`inline-flex ${boxClass} items-center justify-center bg-(--mg-primary) text-white font-extrabold shadow-sm`}
        >
          MG
        </span>
      )}
      {showText && (
        <span className={`font-extrabold tracking-tight text-(--mg-text) ${textClassName || "text-base"}`}>
          MedGraph
        </span>
      )}
    </span>
  );
}