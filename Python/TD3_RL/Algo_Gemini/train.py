import torch
from config import Config
from motor_env import DCMotorEnv
from td3 import ReplayBuffer, TD3Agent


def train(episodes: int = 250, save_path: str = "td3_actor.pt"):
    cfg = Config()
    env = DCMotorEnv(cfg)
    agent = TD3Agent(cfg)
    buf = ReplayBuffer(cfg.state_dim, cfg.action_dim, cfg.buffer_size)

    for ep in range(1, episodes + 1):
        s, _ = env.reset()
        ep_ret, done = 0.0, False
        while not done:
            a = env.action_space.sample() if buf.size < 1000 else agent.select_action(s, cfg.expl_noise)
            s2, r, term, trunc, _ = env.step(a)
            done = term or trunc
            buf.add(s, a, r, s2, done)
            agent.train_step(buf)
            s, ep_ret = s2, ep_ret + r

        if ep % 25 == 0:
            print(f"Épisode {ep:3d}/{episodes} | Récompense : {ep_ret:7.2f}")

    torch.save(agent.actor.state_dict(), save_path)
    print(f"Politique sauvegardée dans {save_path}")


if __name__ == "__main__":
    train()