# Theoretical background

## Floating-base dynamics and contact

In a generic constrained floating-base model,

$$M(q)\ddot q+h(q,\dot q)=S^{\mathsf T}\tau+J_c(q)^{\mathsf T}\lambda_c+J_\ell(q)^{\mathsf T}\lambda_\ell.$$

Here $q$ contains base and joint coordinates, $S$ selects actuated joints, $\tau$ is joint torque in N·m, $J_c$ maps velocity to the external contact constraints, and $J_\ell$ describes the closed linkage. The contact and linkage multipliers are $\lambda_c,\lambda_\ell$. This is a model interpretation, rather than a direct transcription of MuJoCo's numerical constraint solver. The deployed robot has six controlled joints, while raw simulator state contains redundant, passive and base coordinates. A change to contacts, loop closure, geometry or reset can alter the effective problem without changing actuator names.

For a planar point at position $x(q_a)$ driven by actuator coordinates $q_a$, $\dot x=J(q_a)\dot q_a$ and virtual work gives $\tau_a=J^{\mathsf T}F$. A rigid loop admits multiple assembly branches, and near a toggle a poorly conditioned Jacobian can magnify changes in force or position. The September studies used branch-aware kinematics, verified candidate Jacobians and workspace paths, then dynamic rail/flight bounds. A large single-leg bound certifies only the sampled criterion and model assumptions. It does not establish a closed-loop running gait or a safe physical pose.

A quasi-static flat-floor stand requires the projection of the centre of mass to lie in the convex support region and the contact forces to balance gravity and moment. A point or line support has little tolerance to fore-aft error. Two loaded contact pads define a different feasible moment range from one loaded pad. Friction bounds tangential force, and grounded sliding can occur without whole-foot lift. DASH-01's stance differs between the continuous V1 sole and the split-pad V2 and X-shape models. Contact support, flat foot, slip, foot displacement and pose retention measure different quantities.

As an explanatory approximation, a constant-height linear inverted pendulum with CoM height $z_c$ has $\omega_0=\sqrt{g/z_c}$ and $\ddot x=\omega_0^2(x-p)$, where $p$ is the centre of pressure. The capture-point coordinate $\xi=x+\dot x/\omega_0$ indicates where a feasible support point can arrest idealised motion. This helps explain why finite fore-aft support constrains push recovery. The policy and simulator do not implement this reduced model as a complete controller. For a force pulse $F(t)$, impulse $J=\int F\,dt$ in N·s and reference disturbance $\Delta v=J/M$ in m/s. A centred 60 N pulse of 100 ms has impulse 6 N·s. $\Delta v$ is an equivalent free-body disturbance, neither a measured velocity change under contact nor a walking command. An off-centre push also applies a moment $(r-r_{\rm COM})\times F$.

## CAD parameters, CoM and pose

The centre of mass of a multi-body assembly is $r_{\rm COM}=\sum_i m_i r_i/\sum_i m_i$. If an offset is applied only to the torso inertial centre to realise a desired whole-robot shift, $\delta r_{\rm torso}=(M_{\rm total}/m_{\rm torso})\delta r_{\rm COM}$. This is the project's method for measured CoM updates and simulated CoM randomisation. Keep measured physical masses, CAD body masses, principal/full-inertia tensors and independently scaled inertias correctly distinguished. In general the parallel-axis shift for a displacement $d$ is $I_O=I_C+m((d^\mathsf{T}d)I-dd^\mathsf{T})$, and inertia axes must be rotated into the stated frame. The V2 audit specifically retained the supplied export-frame tensors and avoided double-counting components. Do not apply an assumed transform to them a second time.

In a suspended plumb-line CoM measurement, each static pose places the CoM along a line through the suspension point in the gravity direction. Fitting several lines from known suspension configurations identifies an approximate common point. Mount and tilt uncertainty, joint posture during suspension, component mass errors and CAD geometry can affect the inference. The 30 November correction shifted whole-robot CoM by about −8.7 mm in x and +1.8 mm in y relative to the draft. The corresponding torso-centre modification was approximately −23.4 and +4.8 mm. The measured robot mass was around 14.4 kg. The original CAD-v2 corrected locomotion model was 14.594154 kg with its own mass allocation, and the models refer to different assemblies/records. [Evidence E04 and E10](08_REFERENCES_AND_EVIDENCE.md)

Let $q_0$ designate a model zero/keyframe, $q_{\rm ref}$ a measured or projected loaded posture, and $q^*$ a command intended to hold it under load. They have distinct meanings. To first order, with fixed gains and stationary joints, $q^*-q_{\rm ref}\simeq \tau_{\rm support}/K_p$ componentwise, provided coupling, caps, effective stiffness and signs are accounted for. A nominal preload encodes this effect. The standing pose calculated by the model and a hardware target at identical encoder values can still differ by degrees if geometry, reference or compliance differs. P4 is the 6 December command and P5 the observed loaded posture. STAND-08's model reference projects P5 into a feasible rigid configuration. T1 was proposed to distinguish geometry/zero errors from load-dependent compliance by measuring segment angles with the robot standing and suspended.

## Actuation, delay and sensing

The simulated joint law is approximately

$$\tau_{\rm req}=K_p(q^*-q)-K_d\dot q,\qquad \tau=\operatorname{clip}(\tau_{\rm req},-\tau_{\rm lim},\tau_{\rm lim}).$$

$K_p$ is in N·m/rad and $K_d$ in N·m·s/rad. The model uses the six named drives, position bounds and a torque–speed envelope. In BalanceRL's simplified drive model $\tau_{\rm lim}=\min(\tau_{\rm peak}s,\ K_t\max(V_{\rm bus}-K_t|\dot q|,0)/R)$. Here $s$ is the draw's torque scale, $K_t$ an output-side model torque constant, $R$ effective resistance and $V_{\rm bus}$ model bus voltage. $K_t$ and $R$ in this envelope are model parameters, not a substitution for every measurement of the hardware's torque/current conversion. A single-node thermal model uses

$$\dot x_T=\big((\tau_{\rm rms}/\tau_{\rm cont})^2-x_T\big)/\tau_T,$$

with a 45 s time constant in the BalanceRL model. Its derating assumptions differ from the live drive and governor. Specific model values belong with the frozen config.

The hardware bench found that CubeMars MIT command gains represent current impedance. In the nominal linear approximation, $I_q=k_p^{\rm drive}(q^*-q)+k_d^{\rm drive}(\dot q^*-\dot q)$, then $\tau\approx K_t^{\rm joint} I_q$. A commanded SI stiffness therefore needs conversion by $K_t^{\rm joint}$. The 30 November bench measured about 49–50 A/rad slope at wire gain 50. The documented approximate conversion was 1.85 N·m/A on the AKE90-8 leg actuator and around 4 N·m/A on the AK60 hip rolls. Commit cc1bfa5 corrected a previously missing conversion. Values estimated by this bench and model still need distinction from a signed, known-load measurement of all joints. Drive internal $K_{p,I},K_{i,I}$ govern the current loop. They are not the learned Kp/Kd or an alternative unit notation for them.

Delay and sampling change closed-loop performance. In the nominal BalanceRL setting, physics runs at 1 kHz and fresh policy commands at 100 Hz. The model samples roughly 6–18 ms of transport delay under the full relevant draw, with a nominal 12 ms parameter. A held command or missed tick changes when a target becomes active. Changing the actor cadence from 100 Hz to 50 Hz doubles the update period from 10 to 20 ms. It can reduce evaluation CPU use and can worsen or change correction dynamics. In the existing observation history a stride of two spans 20 ms between samples at 100 Hz and 40 ms at 50 Hz. A separate simulator delay routine assumes 10 ms command history slots. A well-controlled 50 Hz comparison accounts for those timescales and keeps robot-loop rate, command replay and worker timing distinct.

The actor reconstructs state from measured joint positions **relative to its stance**, velocities, torque estimates from current, gravity direction, gyro and past action. The simulator injects sensor noise, bias, possible sample dropout and calibration variations. Velocity supplied to the actor comes from a learned proprioceptive estimator. Ground-truth base velocity and other privileged features train the critic/estimator. They cannot be treated as direct hardware measurements. Slow exponentially weighted measurements obey $z_t=e^{-\Delta t/\tau}z_{t-1}+(1-e^{-\Delta t/\tau})y_t$. Long time constants reduce noise but cannot uniquely separate constant CoM shift from an IMU alignment error without other excitation or calibration.

## Learned feedback and structured action spaces

For locomotion, a Fourier reference can be written as $q^*(\phi)=\bar q+\sum_{n=1}^{3}(A_n\sin n\phi+B_n\cos n\phi)+\Delta q_{\rm residual}$. Phases, normalisation, motor signs, gait parameters, gain mapping and frequency are specified by the actual gait implementation. This formula illustrates the decomposition. The v2 locomotion policy latches a gait specification and updates live residuals every tick. It should not be confused with the direct 18-output balance policy.

In BalanceRL, $a\in[-1,1]^{18}$ gives three groups of six outputs. The position reference is the nominal preload plus scaled joint offsets and the optional reflex, clipped to joint bounds, filtered and slew-limited. For gain $K$ with nominal $K_0$ and bounds $K_{\min},K_{\max}$, negative action uses $K=K_0(K_0/K_{\min})^a$ and nonnegative action uses $K=K_0(K_{\max}/K_0)^a$. Thus $a=-1,0,1$ gives the low, nominal and high gain. The STAND-08 $K_{\min}$ differs by joint. The physical effective gain also depends on model/hardware scaling. Optional pitch feedback from measured gravity and gyro adds antisymmetric thigh offsets, and stays enabled in the resolved STAND-08 configurations.

## PPO, curricula and evaluation

For a rollout generated by $\pi_{\rm old}$, PPO uses a clipped likelihood-ratio surrogate with

$$r_t(\theta)=\pi_\theta(a_t|s_t)/\pi_{\rm old}(a_t|s_t),\qquad
L^{\rm clip}=\mathbb{E}[\min(r_t\hat A_t,\operatorname{clip}(r_t,1-\epsilon,1+\epsilon)\hat A_t)].$$

For standard GAE, $\delta_t=r_t^{\rm reward}+\gamma V(s_{t+1})-V(s_t)$ and $\hat A_t=\sum_{\ell\ge0}(\gamma\lambda)^\ell\delta_{t+\ell}$ with appropriate termination/truncation treatment. The project uses sampled Gaussian actions for rollouts and clipped greedy means for evaluation. Saved observation normalisation is part of deploying or warm-starting the learned controller. Shape-compatible weight reuse alone does not preserve a policy if the plant, zero pose, action map or statistics change. Consult the executable rollout/update code and frozen checkpoint for exact normalisation and masks.

The design uses dense reward to support learning and independent gates for task acceptance. Survival, pose, stillness, force loading, valid swing, symmetry and foot clearance are non-identical objectives. Choosing a policy from repeated evaluation on one set favours performance on that set. A later replay with a different time grid, compiler, reset draw or contact model should be treated as a separate observation unless parity is shown. The semester's results provide examples of reward exploitation, evaluation metric change and protocol-specific improvement.

## Academic sources and appropriate use

- Morand's local DASH-01 thesis supplies predecessor hardware, measured-model motivation, running action-space experiments, and sprint results. Aebi is listed as the mechanical predecessor in the local bibliography.
- Todorov, Erez and Tassa (2012) support describing MuJoCo as the physics engine. Schulman et al. (2017) support PPO. Rudin et al. (CoRL, 2021) supply context for massively parallel locomotion training.
- Kajita et al. (2001) and Pratt et al. (2006) support reduced-order LIPM/capture-point context. They do not validate the full DASH-01 stance or its exact study-specific thresholds.
- Tobin et al. (2017) and Tan et al. (2018) support domain randomisation/sim-to-real framing. Peng and van de Panne (2017) and Peng et al. (2018) support discussing action-space choices and imitation. STOP-03 used the project's fixed-stance demonstration and rehearsal pipeline.
- Use the local BibTeX keys and thesis page references in [the evidence ledger](08_REFERENCES_AND_EVIDENCE.md). Equations above that are standard theory are explanatory. Exact policies, limits and conclusions come from the project's additional sources.
