(function () {
  const { rawRequest, session } = window.SafeRouteApi;
  const cfg = window.SAFEROUTE_CONFIG;
  const loginForm = document.getElementById("login-form");
  const registerForm = document.getElementById("register-form");
  const forgotForm = document.getElementById("forgot-form");
  const alertBox = document.getElementById("login-alert");
  const loginSubmit = document.getElementById("login-submit");
  const loginSpinner = document.getElementById("login-spinner");
  const registerCodeGroup = document.getElementById("register-code-group");
  const registerSubmit = document.getElementById("register-submit");
  const registerResend = document.getElementById("register-resend");
  const modeButtons = {
    login: document.getElementById("auth-mode-login"),
    register: document.getElementById("auth-mode-register"),
    forgot: document.getElementById("auth-mode-forgot"),
  };

  const REASONS = {
    expired: ["warning", "Your session has expired. Please log in again."],
    logged_out: ["success", "You have been logged out."],
    forbidden: ["danger", "Your account does not have access to the School Admin Dashboard."],
    register: ["success", "Your account has been created. You can now sign in."],
  };

  function showAlert(kind, text) {
    alertBox.className = "alert alert-" + kind;
    alertBox.textContent = text;
    alertBox.hidden = false;
  }

  function setMode(mode) {
    Object.entries(modeButtons).forEach(([key, element]) => {
      const shouldShow = key === mode;
      element.hidden = !shouldShow;
    });
    document.getElementById("show-login").hidden = mode === "login";
    document.getElementById("show-register").disabled = mode === "register";
    document.getElementById("show-forgot").disabled = mode === "forgot";
  }

  let resendCountdown = 0;

  function setResendButtonLabel() {
    if (resendCountdown > 0) {
      registerResend.disabled = true;
      registerResend.textContent = `Resend code (${resendCountdown}s)`;
      return;
    }
    registerResend.disabled = false;
    registerResend.textContent = "Resend code";
  }

  function startResendCountdown(seconds = 60) {
    resendCountdown = seconds;
    setResendButtonLabel();
    window.clearInterval(window.__safeRouteResendTimer);
    window.__safeRouteResendTimer = window.setInterval(() => {
      resendCountdown -= 1;
      if (resendCountdown <= 0) {
        window.clearInterval(window.__safeRouteResendTimer);
        resendCountdown = 0;
      }
      setResendButtonLabel();
    }, 1000);
  }

  function setRegisterFlow(stage) {
    const codeEntered = stage === "confirm";
    registerCodeGroup.hidden = !codeEntered;
    registerSubmit.textContent = codeEntered ? "Verify and create account" : "Send verification code";
    if (codeEntered) {
      registerForm.code.focus();
      startResendCountdown(60);
      registerResend.hidden = false;
    } else {
      registerResend.hidden = true;
      registerResend.disabled = true;
      registerResend.textContent = "Resend code";
      window.clearInterval(window.__safeRouteResendTimer);
    }
  }

  const params = new URLSearchParams(window.location.search);
  const initialMode = params.get("mode");
  const reason = params.get("reason");
  if (reason && REASONS[reason]) showAlert(...REASONS[reason]);
  else if (session.accessToken()) window.location.replace(cfg.homePage);

  if (initialMode === "register") setMode("register");
  else if (initialMode === "forgot") setMode("forgot");
  else setMode("login");

  registerResend.addEventListener("click", async () => {
    if (registerResend.disabled) return;
    try {
      const payload = await rawRequest("/auth/register-resend", {
        method: "POST",
        auth: false,
        body: { email: registerForm.email.value.trim() },
      });
      showAlert("success", payload.message || "A new verification code has been sent to your email.");
      setRegisterFlow("confirm");
      registerForm.code.value = "";
    } catch (err) {
      showAlert("danger", err.message);
    }
  });

  document.getElementById("show-register").addEventListener("click", () => setMode("register"));
  document.getElementById("show-forgot").addEventListener("click", () => setMode("forgot"));
  document.getElementById("show-login").addEventListener("click", () => setMode("login"));

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!loginForm.checkValidity()) {
      loginForm.classList.add("was-validated");
      return;
    }
    loginSubmit.disabled = true;
    loginSpinner.hidden = false;
    alertBox.hidden = true;
    try {
      const payload = await rawRequest("/auth/login", {
        method: "POST",
        auth: false,
        body: { email: loginForm.email.value.trim(), password: loginForm.password.value },
      });
      const roles = payload.data.user.roles;
      if (!roles.includes("SCHOOL_ADMIN") && !roles.includes("TRANSPORT_MANAGER")) {
        session.save(payload.data);
        await window.SafeRouteApi.logout("forbidden");
        return;
      }
      session.save(payload.data);
      window.location.replace(cfg.homePage);
    } catch (err) {
      showAlert("danger", err.message);
      loginForm.password.value = "";
      loginForm.password.focus();
    } finally {
      loginSubmit.disabled = false;
      loginSpinner.hidden = true;
    }
  });

  registerForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const formIsConfirm = !registerCodeGroup.hidden;
    if (!registerForm.checkValidity()) {
      registerForm.classList.add("was-validated");
      return;
    }
    try {
      if (formIsConfirm) {
        const payload = await rawRequest("/auth/register-confirm", {
          method: "POST",
          auth: false,
          body: {
            email: registerForm.email.value.trim(),
            code: registerForm.code.value.trim(),
          },
        });
        session.save(payload.data);
        showAlert("success", "Account verified and ready. Redirecting to the dashboard...");
        window.setTimeout(() => window.location.replace(cfg.homePage), 800);
        return;
      }

      const payload = await rawRequest("/auth/register-request", {
        method: "POST",
        auth: false,
        body: {
          full_name: registerForm.full_name.value.trim(),
          email: registerForm.email.value.trim(),
          password: registerForm.password.value,
          school_code: registerForm.school_code.value.trim(),
          school_name: registerForm.school_name.value.trim(),
        },
      });
      showAlert("success", "Verification code has been sent to your email. Enter it below to activate your account.");
      setRegisterFlow("confirm");
      registerForm.code.value = "";
      startResendCountdown(60);
    } catch (err) {
      showAlert("danger", err.message);
    }
  });

  forgotForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!forgotForm.checkValidity()) {
      forgotForm.classList.add("was-validated");
      return;
    }
    try {
      await rawRequest("/auth/forgot-password", {
        method: "POST",
        auth: false,
        body: { email: forgotForm.email.value.trim() },
      });
      showAlert("success", "If the account exists for this email, a reset link has been sent.");
      forgotForm.reset();
      setTimeout(() => setMode("login"), 1200);
    } catch (err) {
      showAlert("danger", err.message);
    }
  });
})();
